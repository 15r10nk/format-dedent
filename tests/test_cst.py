"""Regression tests for source-preserving transformations."""

import sys

import pytest
from testing import run_and_check

from format_dedent.add_dedent import add_dedent, use_dedent_keyword
from format_dedent.formatter import check_format, format_dedent_strings


def test_implicit_concatenation_with_different_indentation():
    source = (
        'def example():\n    return (\n        """a\n"""\n'
        '        "b"\n      "c"\n    )\ncheck_string(example())\n'
    )
    assert add_dedent(source) == source


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
@pytest.mark.parametrize("add_mode", [False, True])
def test_source_line_endings(newline, add_mode):
    literal = '"""\\\nhello\nworld\n"""'
    expression = literal if add_mode else f"dedent({literal})"
    source = (
        "# café\nfrom textwrap import dedent\n"
        f"def example():\n    return {expression}\n"
        "check_string(example())\n"
    ).replace("\n", newline)
    if add_mode:
        source_with_dedent = add_dedent(source)
    else:
        source_with_dedent = source
    result = format_dedent_strings(source_with_dedent)
    run_and_check(source, result)
    assert result.endswith(newline)
    assert result.startswith("# café" + newline)
    assert format_dedent_strings(result) == result
    keyword = use_dedent_keyword(result, "<test>")
    assert "dedent(text=" in keyword
    run_and_check(source, keyword)


def test_existing_keyword_and_aliased_calls():
    source = (
        "from textwrap import dedent as dd\n"
        'check_string(dd(text="""\\\nhello\nworld\n"""))\n'
    )
    result = format_dedent_strings(source)
    assert "    hello\n    world" in result
    run_and_check(source, result)


def test_local_dedent_function_is_unchanged():
    source = (
        "def dedent(text):\n    return text\n"
        'check_string(dedent("""\\\nhello\nworld\n"""))\n'
    )
    assert format_dedent_strings(source) == source


def test_comments_and_parenthesized_arguments_are_preserved():
    source = (
        "from textwrap import dedent\n"
        "check_string(dedent(  # keep this comment\n"
        '    ("""\\\nhello\nworld\n"""),  # and this one\n'
        "))\n"
    )
    result = use_dedent_keyword(format_dedent_strings(source), "<test>")
    assert "# keep this comment" in result
    assert "# and this one" in result
    assert "text=(" in result
    run_and_check(source, result)


def test_check_format_detects_changes_to_aliased_keyword_calls():
    original = 'from textwrap import dedent as dd\nvalue = dd(text="hello")\n'
    changed = original.replace("hello", "goodbye")
    assert check_format(original, original) == (True, "")
    assert check_format(original, changed)[0] is False
    assert check_format(original, "def broken(:")[0] is False


def test_template_strings_are_left_unchanged():
    # Older LibCST is used only on Python 3.8, whose parser cannot read t-strings.
    if sys.version_info < (3, 9):
        pytest.skip("template-string parsing requires current LibCST")
    source = 'value = t"""hello\nworld\n"""\n'
    assert add_dedent(source) == source
    assert format_dedent_strings(source) == source
