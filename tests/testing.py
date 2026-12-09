"""Shared helpers for executing and checking the format-dedent CLI."""

import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional


def run_and_check(source1: str, source2: str) -> None:
    """Execute both sources and compare the strings passed to check_string()."""
    captured = []
    for filename, source in (("<original>", source1), ("<formatted>", source2)):
        strings = []

        def check_string(value):
            assert isinstance(value, str)
            strings.append(value)

        namespace = {"check_string": check_string}
        exec(compile(source, filename, "exec", dont_inherit=True), namespace)
        captured.append(strings)

    assert captured[0] == captured[1]


def run_cli(
    args_list: List[str],
    files_dict: Optional[Dict[str, str]] = None,
    expected_stdout: Optional[str] = None,
    expected_stderr: Optional[str] = None,
    expected_stderr_contains: Optional[str] = None,
    changed_files_dict: Optional[Dict[str, str]] = None,
    stdin_input: Optional[str] = None,
    return_code: int = 0,
) -> str:
    """
    Run the format-dedent CLI in a subprocess within a temporary directory.

    On success, execute the original and formatted sources and compare the
    strings they pass to check_string(), in order.

    Args:
        args_list: Command line arguments (not including the script name)
        files_dict: Dictionary of {filename: content} to create before running
        expected_stdout: Expected stdout content (if None, not checked)
        expected_stderr: Expected stderr content (if None, not checked)
        expected_stderr_contains: Text that must occur in stderr (if provided)
        changed_files_dict: Dictionary of {filename: expected_content} after running
        stdin_input: Input to provide via stdin (if None, no stdin input)
        return_code: Expected return code (default: 0)

    Returns:
        The captured standard output after checking expectations.

    Raises:
        AssertionError: If outputs don't match expectations
    """
    files_dict = files_dict or {}
    changed_files_dict = changed_files_dict or {}

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)

        # Create input files
        for filename, content in files_dict.items():
            file_path = tmp_path / filename
            file_path.parent.mkdir(parents=True, exist_ok=True)
            file_path.write_text(content)

        # Find the format-dedent script
        # Assuming we're running from the tests directory
        main_module = (
            Path(__file__).parent.parent / "src" / "format_dedent" / "__main__.py"
        )

        # Run the CLI
        cmd = [sys.executable, str(main_module)] + args_list
        result = subprocess.run(
            cmd,
            cwd=tmp_path,
            capture_output=True,
            text=True,
            input=stdin_input,
        )

        # Check return code
        assert result.returncode == return_code, (
            f"Return code mismatch:\n"
            f"Expected: {return_code}\n"
            f"Got: {result.returncode}\n"
            f"Stderr: {result.stderr}"
        )

        # Check stdout
        if expected_stdout is not None:
            assert result.stdout == expected_stdout, (
                f"Stdout mismatch:\n"
                f"Expected:\n{expected_stdout}\n"
                f"Got:\n{result.stdout}"
            )

        # Check stderr
        if expected_stderr is not None:
            assert result.stderr == expected_stderr, (
                f"Stderr mismatch:\n"
                f"Expected:\n{expected_stderr}\n"
                f"Got:\n{result.stderr}"
            )

        if expected_stderr_contains is not None:
            assert expected_stderr_contains in result.stderr, (
                f"Expected stderr to contain:\n{expected_stderr_contains}\n"
                f"Got:\n{result.stderr}"
            )

        # Check changed files
        for filename, expected_content in changed_files_dict.items():
            file_path = tmp_path / filename
            assert file_path.exists(), f"File {filename} was not created"
            actual_content = file_path.read_text()
            assert actual_content == expected_content, (
                f"File {filename} content mismatch:\n"
                f"Expected:\n{expected_content}\n"
                f"Got:\n{actual_content}"
            )

        if result.returncode == 0:
            if stdin_input is not None:
                run_and_check(stdin_input, result.stdout)
            elif "--write" in args_list or "-w" in args_list:
                for filename, source in files_dict.items():
                    if filename.endswith(".py"):
                        run_and_check(source, (tmp_path / filename).read_text())
            else:
                sections = re.split(r"(?m)^=== (.+) ===\n", result.stdout)
                if len(sections) > 1:
                    for filename, formatted in zip(sections[1::2], sections[2::2]):
                        run_and_check(files_dict[filename], formatted)
                else:
                    sources = [
                        source
                        for filename, source in files_dict.items()
                        if filename.endswith(".py")
                    ]
                    if sources:
                        assert len(sources) == 1
                        run_and_check(sources[0], result.stdout)

    return result.stdout
