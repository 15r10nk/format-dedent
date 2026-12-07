"""Formatting logic for dedent strings."""

import ast
import io
import textwrap
import tokenize
from typing import Optional, Tuple

from .ast_helpers import find_dedent_strings


def format_string_content(content: str, indent_level: int = 0) -> str:
    """
    Format the content of a string by indenting it properly.
    The content will be indented to align with the opening quote.

    Args:
        content: The string content to format
        indent_level: The target indentation level (in spaces) - aligns with the opening quote

    Returns:
        The formatted string with proper indentation
    """
    # First dedent to get the "real" content without any indentation
    dedented = textwrap.dedent(content)

    # Split lines while preserving the exact line endings (including \r\n, \r, etc.)
    lines = dedented.splitlines(keepends=True)

    # Handle edge case of empty string or string without newlines
    if not lines:
        return dedented

    # Find first and last non-empty lines (checking stripped content)
    first_non_empty = 0
    last_non_empty = len(lines) - 1

    for i, line in enumerate(lines):
        if line.strip():
            first_non_empty = i
            break

    for i in range(len(lines) - 1, -1, -1):
        if lines[i].strip():
            last_non_empty = i
            break

    # Keep leading/trailing empty lines but process the content
    result_lines = []
    indent_str = " " * indent_level  # Use the exact indentation level passed

    for i, line in enumerate(lines):
        if i < first_non_empty or i > last_non_empty:
            # Keep empty lines at start/end as-is (preserving line endings)
            result_lines.append(line)
        elif line.strip():
            # Non-empty line: add indentation, preserve line ending
            # Strip the line ending, add indent, then re-add line ending
            line_content = line.rstrip("\r\n")
            line_ending = line[len(line_content) :]  # Extract original line ending
            result_lines.append(indent_str + line_content + line_ending)
        else:
            # Empty line in the middle: keep it as-is
            result_lines.append(line)

    # Concatenate (lines already have their endings)
    return "".join(result_lines)


def check_format(
    original_code: str, formatted_code: str, filename: str = "<string>"
) -> Tuple[bool, str]:
    """
    Check that formatting doesn't change the semantics of dedent strings.

    Verifies that dedent(original_string) == dedent(formatted_string) for all
    dedent() calls in the code.

    Args:
        original_code: The original source code
        formatted_code: The formatted source code
        filename: Optional filename for error messages

    Returns:
        Tuple of (success: bool, error_message: str)
        If success is True, error_message is empty.
        If success is False, error_message contains details about the mismatch.
    """
    # Parse both versions
    try:
        original_tree = ast.parse(original_code)
        formatted_tree = ast.parse(formatted_code)
    except SyntaxError as e:
        return False, f"Syntax error during validation: {e}"

    # Find dedent strings in both
    original_strings = find_dedent_strings(original_tree)
    formatted_strings = find_dedent_strings(formatted_tree)

    # Should have the same number of dedent calls
    if len(original_strings) != len(formatted_strings):
        return False, (
            f"Number of dedent() calls changed: "
            f"original={len(original_strings)}, formatted={len(formatted_strings)}"
        )

    # Compare each pair of dedent strings
    for i, (orig_node, fmt_node) in enumerate(zip(original_strings, formatted_strings)):
        assert isinstance(orig_node.value, str)
        assert isinstance(fmt_node.value, str)
        orig_dedented = textwrap.dedent(orig_node.value)
        fmt_dedented = textwrap.dedent(fmt_node.value)

        if orig_dedented != fmt_dedented:
            # Create detailed error message
            error_lines = [
                f"\nValidation failed for dedent() call #{i + 1} at {filename}:{orig_node.lineno}:{orig_node.col_offset}",
                "\n--- Original string (repr) ---",
                repr(orig_node.value),
                "\n--- After dedent(original) ---",
                repr(orig_dedented),
                "\n--- Formatted string (repr) ---",
                repr(fmt_node.value),
                "\n--- After dedent(formatted) ---",
                repr(fmt_dedented),
                "\n--- Difference ---",
            ]

            # Show character-by-character difference for the first mismatch
            min_len = min(len(orig_dedented), len(fmt_dedented))
            for j in range(min_len):
                if orig_dedented[j] != fmt_dedented[j]:
                    error_lines.append(
                        f"First difference at position {j}: "
                        f"original={repr(orig_dedented[j])} vs formatted={repr(fmt_dedented[j])}"
                    )
                    break

            if len(orig_dedented) != len(fmt_dedented):
                error_lines.append(
                    f"Length difference: original={len(orig_dedented)}, formatted={len(fmt_dedented)}"
                )

            return False, "\n".join(error_lines)

    return True, ""


def format_dedent_strings(
    source: str, filename: str = "<string>", *, line_length: Optional[int] = None
) -> str:
    """
    Format only the literal string arguments of textwrap.dedent() calls.

    Args:
        source: Python source code as a string
        filename: Optional filename for error messages (default: "<string>")

    Returns:
        The formatted source code
    """
    source_lines = io.StringIO(source).readlines()

    # Parse the AST
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError as e:
        raise SyntaxError(f"Error parsing {filename}: {e}") from e

    # Find dedent strings
    dedent_strings_list = find_dedent_strings(tree)

    if not dedent_strings_list:
        return source

    # Sort by position (reverse order so we can replace from bottom to top)
    dedent_strings = sorted(
        dedent_strings_list,
        key=lambda node: (node.lineno, node.col_offset),
        reverse=True,
    )

    # Pre-calculate cumulative line positions for O(n) lookups instead of O(n²)
    line_positions = [0]
    for line in source_lines:
        line_positions.append(line_positions[-1] + len(line.encode("utf-8")))

    # Convert source to list of characters for easier manipulation
    source_chars = list(source.encode("utf-8"))

    # Replace each dedent string
    for node in dedent_strings:
        lineno = node.lineno
        col_offset = node.col_offset
        end_lineno = node.end_lineno
        end_col_offset = node.end_col_offset
        assert end_lineno is not None
        assert end_col_offset is not None
        opening_quote_col = node.col_offset
        # Convert to 0-based indexing
        start_line = lineno - 1
        end_line = end_lineno - 1

        # Calculate actual position in source using pre-calculated positions
        start_pos = line_positions[start_line] + col_offset
        end_pos = line_positions[end_line] + end_col_offset

        # Extract the original string literal (including quotes)
        original_literal = bytes(source_chars[start_pos:end_pos]).decode("utf-8")

        # Determine quote style
        if original_literal.startswith('"""') or original_literal.startswith("'''"):
            quote = original_literal[:3]
            quote_len = 3
        elif original_literal.startswith('"') or original_literal.startswith("'"):
            quote = original_literal[0]
            quote_len = 1
        else:
            continue  # Skip if we can't determine quote style

        tokens = tokenize.generate_tokens(io.StringIO(f"({original_literal})").readline)
        if sum(token.type == tokenize.STRING for token in tokens) != 1:
            continue

        # Check if there's a backslash after the opening quotes (line continuation)
        has_backslash = original_literal[quote_len : quote_len + 1] == "\\"

        original_content = str(node.value)

        # Determine the correct indentation for the content
        # Get the line where the opening quote is
        quote_line = source_lines[start_line].rstrip("\n\r")
        first_non_space = len(quote_line) - len(quote_line.lstrip())

        # Check if the opening quote is at the start of the line (possibly with leading whitespace)
        if opening_quote_col == first_non_space:
            # Quote is at the start of the line, use its indentation
            content_indent = opening_quote_col
        else:
            # Quote is after other code on the line, use line indentation + 4
            content_indent = first_non_space + 4

        if line_length is not None:
            content_lines = textwrap.dedent(original_content).split("\n")
            if not original_content.endswith("\n"):
                # Keep room for the closing delimiter and a following comma.
                content_lines[-1] += quote + ","
            widest = max(map(len, content_lines))
            content_indent = min(content_indent, max(0, line_length - widest))
            has_backslash = not original_content.startswith("\n")

        # Format the content with proper indentation
        formatted_content = format_string_content(original_content, content_indent)

        # Escape the formatted content for the target quote style
        # We need to escape backslashes first, then special characters, then quotes
        escaped_content = formatted_content

        # Escape backslashes first (must be first!)
        escaped_content = escaped_content.replace("\\", "\\\\")

        # Escape special characters that need to be preserved as escape sequences
        # We need to preserve \r, \f, \v, \a, \b as escape sequences
        escaped_content = escaped_content.replace("\r", "\\r")
        escaped_content = escaped_content.replace("\f", "\\f")
        escaped_content = escaped_content.replace("\v", "\\v")
        escaped_content = escaped_content.replace("\a", "\\a")
        escaped_content = escaped_content.replace("\b", "\\b")
        # Note: \t and \n are handled separately - \t for tabs, \n for newlines
        # We DON'T escape \n because newlines are actual line breaks in the string literal
        # We DON'T escape \t because tabs should be preserved as-is

        # Escape quote sequences specific to the quote style being used
        if quote == '"""':
            # In triple double quotes, escape any """ sequences
            escaped_content = escaped_content.replace('"""', r"\"\"\"")
        elif quote == "'''":
            # In triple single quotes, escape any ''' sequences
            escaped_content = escaped_content.replace("'''", r"\'\'\'")
        elif quote == '"':
            escaped_content = escaped_content.replace('"', '\\"')
        elif quote == "'":
            escaped_content = escaped_content.replace("'", "\\'")

        # Reconstruct the string literal
        # If there was a backslash after the opening quote, we need to add newline after it
        if has_backslash:
            # Backslash continuation: add newline after backslash
            opening = f"{quote}\\\n"
        else:
            opening = quote

        # Add proper indentation to the closing quote if the content ends with a newline
        if escaped_content.endswith("\n"):
            # Remove the trailing newline and add closing quote at the line's indentation
            formatted_literal = (
                f"{opening}{escaped_content[:-1]}\n{' ' * first_non_space}{quote}"
            )
        else:
            formatted_literal = f"{opening}{escaped_content}{quote}"

        try:
            formatted_value = ast.literal_eval(formatted_literal)
        except (SyntaxError, ValueError):
            continue
        if textwrap.dedent(formatted_value) != textwrap.dedent(original_content):
            continue

        # Replace in source
        source_chars[start_pos:end_pos] = formatted_literal.encode("utf-8")

    # Convert back to string
    formatted_source = bytes(source_chars).decode("utf-8")

    # Verify that formatting preserves semantics
    success, error_msg = check_format(source, formatted_source, filename)
    if not success:
        raise RuntimeError(f"Formatting validation failed for {filename}:\n{error_msg}")

    return formatted_source
