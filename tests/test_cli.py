"""CLI integration tests for format-dedent."""

from textwrap import dedent

from inline_snapshot import snapshot
from testing import run_cli


def test_add_dedent_preserves_future_imports_and_unicode():
    source = (
        '"""Module documentation."""\n'
        "from __future__ import annotations\n\n"
        "def example():\n"
        '    """Describe the function.\nMore documentation.\n"""\n'
        '    café = """\\\nHello\nGoodbye\n"""\n'
        "    return café\n"
        "check_string(example())\n"
        "check_string(example.__doc__)\n"
        "check_string(__doc__)\n"
    )
    run_cli(
        args_list=["--add-dedent"],
        stdin_input=source,
        expected_stdout=snapshot(
            dedent(
                '''\
                """Module documentation."""
                from __future__ import annotations
                from textwrap import dedent

                def example():
                    """Describe the function.
                More documentation.
                """
                    café = dedent("""\\
                        Hello
                        Goodbye
                    """)
                    return café
                check_string(example())
                check_string(example.__doc__)
                check_string(__doc__)
                '''
            )
        ),
    )


def test_add_dedent_honors_line_length_and_uses_keyword_argument():
    line = "1234567890" * 4
    source = (
        f'def example():\n    return """\\\n{line}\n"""\n' "check_string(example())\n"
    )
    args = [
        "--add-dedent",
        "--line-length",
        "44",
        "--keyword-argument",
    ]
    result = run_cli(
        args_list=args,
        stdin_input=source,
        expected_stdout=snapshot(
            dedent(
                '''\
                from textwrap import dedent

                def example():
                    return dedent(text="""\\
                    1234567890123456789012345678901234567890
                    """)
                check_string(example())
                '''
            )
        ),
    )
    run_cli(args_list=args, stdin_input=result, expected_stdout=result)

    run_cli(
        args_list=[
            "--line-length",
            "40",
            "--keyword-argument",
        ],
        stdin_input=result,
        expected_stdout=snapshot(
            dedent(
                '''\
                from textwrap import dedent

                def example():
                    return dedent(text="""\\
                1234567890123456789012345678901234567890
                    """)
                check_string(example())
                '''
            )
        ),
    )


def test_add_dedent_counts_escaped_source_width():
    line = "a" * 29 + r"\folder"
    source_line = line.replace("\\", "\\\\")
    source = (
        f'def example():\n    return """\\\n{source_line}\n"""\n'
        "check_string(example())\n"
    )
    run_cli(
        args_list=["--add-dedent", "--line-length", "44"],
        stdin_input=source,
        expected_stdout=snapshot(
            dedent(
                '''\
                from textwrap import dedent

                def example():
                    return dedent("""\\
                       aaaaaaaaaaaaaaaaaaaaaaaaaaaaa\\\\folder
                    """)
                check_string(example())
                '''
            )
        ),
    )


# Common test strings used across multiple tests
SOURCE = dedent(
    '''    from textwrap import dedent

    message = dedent("""
    line1
    line2
    """)
    check_string(message)
    '''
)

EXPECTED = snapshot(
    dedent(
        '''\
        from textwrap import dedent

        message = dedent("""
            line1
            line2
        """)
        check_string(message)
        '''
    )
)

SYNTAX_ERROR_SOURCE = dedent(
    """    from textwrap import dedent

    # This has a syntax error
    def broken(:
        pass
    """
)


class TestCLIBasics:
    """Test basic CLI functionality."""

    def test_single_file(self):
        """Test formatting a single file."""
        run_cli(
            args_list=["test.py"],
            files_dict={"test.py": SOURCE},
            expected_stdout=EXPECTED,
        )

    def test_single_file_in_place(self):
        """Test formatting a single file in-place."""
        run_cli(
            args_list=["--write", "test.py"],
            files_dict={"test.py": SOURCE},
            changed_files_dict={"test.py": EXPECTED},
        )

    def test_multiple_files(self):
        """Test formatting multiple files."""
        run_cli(
            args_list=["file1.py", "file2.py"],
            files_dict={"file1.py": SOURCE, "file2.py": SOURCE},
            expected_stdout=snapshot(
                dedent(
                    '''\
                    === file1.py ===
                    from textwrap import dedent

                    message = dedent("""
                        line1
                        line2
                    """)
                    check_string(message)

                    === file2.py ===
                    from textwrap import dedent

                    message = dedent("""
                        line1
                        line2
                    """)
                    check_string(message)

                    '''
                )
            ),
        )

    def test_directory(self):
        """Test formatting all Python files in a directory."""
        run_cli(
            args_list=["--write", "src"],
            files_dict={
                "src/test1.py": SOURCE,
                "src/test2.py": SOURCE,
            },
            changed_files_dict={
                "src/test1.py": EXPECTED,
                "src/test2.py": EXPECTED,
            },
        )

    def test_stdin_stdout(self):
        """Test reading from stdin and writing to stdout."""
        run_cli(
            args_list=[],
            stdin_input=SOURCE,
            expected_stdout=EXPECTED,
        )


class TestCLIErrors:
    """Test error handling in CLI."""

    def test_nonexistent_file(self):
        """Test error when file doesn't exist."""

        run_cli(
            args_list=["nonexistent.py"],
            files_dict={},
            expected_stderr=snapshot(
                dedent("Error: Path nonexistent.py does not exist\n")
            ),
            return_code=1,
        )

    def test_non_python_file_warning(self):
        """Test warning for non-Python files."""

        run_cli(
            args_list=["test.txt"],
            files_dict={},
            expected_stderr=snapshot(dedent("Error: Path test.txt does not exist\n")),
            return_code=1,
        )

    def test_syntax_error_in_file(self):
        """Test handling of files with syntax errors via stdin."""

        run_cli(
            args_list=[],
            stdin_input=SYNTAX_ERROR_SOURCE,
            expected_stderr_contains="Error parsing <stdin>:",
            return_code=1,
        )


class TestCLIReturnCodes:
    """Test return codes for various scenarios."""

    def test_successful_format_returns_zero(self):
        """Test that successful formatting returns exit code 0."""
        run_cli(
            args_list=["--write", "test.py"],
            files_dict={"test.py": SOURCE},
            return_code=0,
        )

    def test_stdin_mode_returns_zero(self):
        """Test that stdin mode returns exit code 0 on success."""
        run_cli(
            args_list=[],
            stdin_input=SOURCE,
            return_code=0,
        )


class TestAddDedentCLI:
    """Test the --add-dedent CLI flag."""

    def test_add_dedent_stdin(self):
        """Test --add-dedent with stdin input."""
        input_source = dedent(
            '''            x = """
            hello
            world
            """
            '''
        )
        run_cli(
            args_list=["--add-dedent"],
            stdin_input=input_source,
            expected_stdout=snapshot(
                dedent(
                    '''\
                    x = """
                    hello
                    world
                    """
                    '''
                )
            ),
        )

    def test_add_dedent_file(self):
        """Test --add-dedent with a file."""
        input_source = dedent(
            '''            x = """
            hello
            world
            """

            y = """
                indented
                content
            """
            '''
        )
        expected_output = snapshot(
            dedent(
                '''\
                x = """
                hello
                world
                """

                y = """
                    indented
                    content
                """
                '''
            )
        )

        run_cli(
            args_list=["--add-dedent", "test.py"],
            files_dict={"test.py": input_source},
            expected_stdout=expected_output,
        )

    def test_add_dedent_in_place(self):
        """Test --add-dedent with --write."""
        input_source = dedent(
            '''            def func():
                text = """
            line1
            line2
            """
                return text
            '''
        )
        expected_output = snapshot(
            dedent(
                '''\
                from textwrap import dedent

                def func():
                    text = dedent("""
                        line1
                        line2
                    """)
                    return text
                '''
            )
        )

        run_cli(
            args_list=["--add-dedent", "--write", "test.py"],
            files_dict={"test.py": input_source},
            changed_files_dict={"test.py": expected_output},
        )

    def test_add_dedent_preserves_existing_dedent(self):
        """Test that --add-dedent doesn't double-wrap existing dedent calls."""
        input_source = dedent(
            '''            from textwrap import dedent

            x = dedent("""
            already wrapped
            """)

            y = """
            new string
            """
            '''
        )
        expected_output = snapshot(
            dedent(
                '''\
                from textwrap import dedent

                x = dedent("""
                    already wrapped
                """)

                y = """
                new string
                """
                '''
            )
        )

        run_cli(
            args_list=["--add-dedent", "test.py"],
            files_dict={"test.py": input_source},
            expected_stdout=expected_output,
        )

    def test_add_dedent_multiple_files(self):
        """Test --add-dedent with multiple files."""
        input_source1 = dedent(
            '''            x = """
            hello
            """
            '''
        )
        input_source2 = dedent(
            '''            y = """
            world
            """
            '''
        )

        run_cli(
            args_list=["--add-dedent", "file1.py", "file2.py"],
            files_dict={"file1.py": input_source1, "file2.py": input_source2},
            expected_stdout=snapshot(
                dedent(
                    '''\
                    === file1.py ===
                    x = """
                    hello
                    """

                    === file2.py ===
                    y = """
                    world
                    """

                    '''
                )
            ),
        )

    def test_add_dedent_with_docstring(self):
        """Test --add-dedent with module docstring."""
        input_source = dedent(
            '''            """Module docstring."""

            x = """
            content
            """
            '''
        )
        expected_output = snapshot(
            dedent(
                '''\
                """Module docstring."""

                x = """
                content
                """
                '''
            )
        )

        run_cli(
            args_list=["--add-dedent", "test.py"],
            files_dict={"test.py": input_source},
            expected_stdout=expected_output,
        )


if __name__ == "__main__":
    import pytest

    pytest.main([__file__, "-v"])
