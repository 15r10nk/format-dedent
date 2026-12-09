"""Tests for the shared CLI testing helpers."""

import subprocess

import pytest
from testing import run_and_check, run_cli


@pytest.mark.parametrize(
    "formatted",
    [
        "check_string('changed')\ncheck_string('second')",
        "check_string('first')",
        "check_string('second')\ncheck_string('first')",
    ],
)
def test_run_and_check_rejects_changed_strings(formatted):
    with pytest.raises(AssertionError):
        run_and_check("check_string('first')\ncheck_string('second')", formatted)


def test_run_and_check_uses_separate_namespaces():
    run_and_check(
        "value = 'same'\ncheck_string(value)",
        "assert 'value' not in globals()\ncheck_string('same')",
    )


def test_run_cli_rejects_changed_strings(monkeypatch):
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args=[], returncode=0, stdout="check_string('changed')", stderr=""
        ),
    )
    with pytest.raises(AssertionError):
        run_cli(args_list=[], stdin_input="check_string('original')")
