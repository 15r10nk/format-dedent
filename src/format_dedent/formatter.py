"""Formatting logic for dedent strings."""

import ast
import textwrap
from typing import List, Optional, Tuple

import libcst as cst
from libcst.codemod import CodemodContext
from libcst.codemod.visitors import AddImportsVisitor
from libcst.helpers import get_full_name_for_node

from .cst_helpers import SourceContext, string_argument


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


def _escape_string_content(content: str, quote: str) -> str:
    """Escape content for insertion into a Python string literal."""
    # Escape existing backslashes before introducing any escape sequences.
    escaped_content = content.replace("\\", "\\\\")

    # Keep tabs and newlines as literal whitespace.
    escaped_content = escaped_content.replace("\r", "\\r")
    escaped_content = escaped_content.replace("\f", "\\f")
    escaped_content = escaped_content.replace("\v", "\\v")
    escaped_content = escaped_content.replace("\a", "\\a")
    escaped_content = escaped_content.replace("\b", "\\b")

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

    return escaped_content


def _format_literal(
    node: cst.SimpleString, context: SourceContext, line_length: Optional[int]
) -> cst.SimpleString:
    if node.prefix:
        return node
    original_content = node.evaluated_value
    if not isinstance(original_content, str):
        return node
    quote = node.quote
    position = context.positions[node].start
    line = context.lines[position.line - 1]
    first_non_space = len(line) - len(line.lstrip())
    content_indent = (
        position.column if position.column == first_non_space else first_non_space + 4
    )
    has_backslash = node.value[len(quote) :].startswith("\\")
    if line_length is not None:
        content_lines = _escape_string_content(
            textwrap.dedent(original_content), quote
        ).split("\n")
        if not original_content.endswith("\n"):
            content_lines[-1] += quote + ","
        widest = max(map(len, content_lines))
        content_indent = min(content_indent, max(0, line_length - widest))
        has_backslash = not original_content.startswith("\n")

    escaped = _escape_string_content(
        format_string_content(original_content, content_indent), quote
    )
    opening = quote + "\\\n" if has_backslash else quote
    if escaped.endswith("\n"):
        literal = f"{opening}{escaped[:-1]}\n{' ' * first_non_space}{quote}"
    else:
        literal = f"{opening}{escaped}{quote}"
    try:
        value = ast.literal_eval(literal)
    except (SyntaxError, ValueError):
        return node
    if textwrap.dedent(value) != textwrap.dedent(original_content):
        return node
    literal = literal.replace("\n", context.module.default_newline)
    return node.with_changes(value=literal)


class _DedentTransformer(cst.CSTTransformer):
    def __init__(
        self,
        context: SourceContext,
        *,
        add: bool,
        format_strings: bool,
        keyword: bool,
        line_length: Optional[int],
    ) -> None:
        self.context = context
        self.format_strings = format_strings
        self.keyword = keyword
        self.line_length = line_length
        imports = list(context.dedent_imports()) if add or keyword else []
        self.callable, self.import_end = (
            imports[0] if imports else (cst.Name("dedent"), 0)
        )
        self.safe_imports = {
            get_full_name_for_node(expression): end for expression, end in imports
        }
        self.needs_import = not imports
        self.can_add = add and (bool(imports) or not context.name_used("dedent"))
        self.added = False
        self.changed = False

    @staticmethod
    def _keyword_arg(arg: cst.Arg) -> cst.Arg:
        return arg.with_changes(
            keyword=cst.Name("text"),
            equal=cst.AssignEqual(
                whitespace_before=cst.SimpleWhitespace(""),
                whitespace_after=cst.SimpleWhitespace(""),
            ),
        )

    def leave_SimpleString(
        self, original_node: cst.SimpleString, updated_node: cst.SimpleString
    ) -> cst.BaseExpression:
        if (
            not self.can_add
            or original_node.prefix
            or len(original_node.quote) != 3
            or not any(char in original_node.value for char in "\r\n")
            or self.context.positions[original_node].start.line <= self.import_end
            or self.context.protected(original_node)
        ):
            return updated_node
        value = original_node.evaluated_value
        if not isinstance(value, str) or textwrap.dedent(value) != value:
            return updated_node
        literal = (
            _format_literal(original_node, self.context, self.line_length)
            if self.format_strings
            else updated_node
        )
        arg = cst.Arg(literal.with_changes(lpar=[], rpar=[]))
        if self.keyword:
            arg = self._keyword_arg(arg)
        self.added = self.changed = True
        return cst.Call(
            func=self.callable,
            args=[arg],
            lpar=updated_node.lpar,
            rpar=updated_node.rpar,
        )

    def leave_Call(self, original_node: cst.Call, updated_node: cst.Call) -> cst.Call:
        arg = string_argument(original_node)
        if arg is None or not self.context.is_call(original_node, {"textwrap.dedent"}):
            return updated_node
        assert isinstance(arg.value, cst.SimpleString)
        updated_arg = updated_node.args[0]
        if self.format_strings:
            literal = _format_literal(arg.value, self.context, self.line_length)
            self.changed |= literal.value != arg.value.value
            updated_arg = updated_arg.with_changes(value=literal)
        import_end = self.safe_imports.get(get_full_name_for_node(original_node.func))
        if (
            self.keyword
            and arg.keyword is None
            and import_end is not None
            and self.context.positions[original_node].start.line > import_end
            and any(char in arg.value.value for char in "\r\n")
        ):
            updated_arg = self._keyword_arg(updated_arg)
            self.changed = True
        return updated_node.with_changes(args=[updated_arg])


def transform_source(
    source: str,
    filename: str = "<string>",
    *,
    add: bool = False,
    format_strings: bool = True,
    keyword: bool = False,
    line_length: Optional[int] = None,
) -> str:
    """Apply requested transformations in one pass over a concrete syntax tree."""
    context = SourceContext(source, filename)
    transformer = _DedentTransformer(
        context,
        add=add,
        format_strings=format_strings,
        keyword=keyword,
        line_length=line_length,
    )
    module = context.module.visit(transformer)
    if not transformer.changed:
        return source
    if transformer.added and transformer.needs_import:
        imports = CodemodContext()
        AddImportsVisitor.add_needed_import(imports, "textwrap", "dedent")
        module = module.visit(AddImportsVisitor(imports))
    result = module.code
    if transformer.added:
        try:
            compile(result, filename, "exec", dont_inherit=True)
        except SyntaxError:
            return source
    return result


def format_dedent_strings(
    source: str, filename: str = "<string>", *, line_length: Optional[int] = None
) -> str:
    """Format literal arguments of imported dedent calls, preserving other syntax."""
    return transform_source(source, filename, line_length=line_length)


class _DedentValues(cst.CSTVisitor):
    def __init__(self, context: SourceContext) -> None:
        self.context = context
        self.values: List[str] = []

    def visit_Call(self, node: cst.Call) -> None:
        arg = string_argument(node)
        if arg is not None and self.context.is_call(node, {"textwrap.dedent"}):
            assert isinstance(arg.value, cst.SimpleString)
            value = arg.value.evaluated_value
            if isinstance(value, str):
                self.values.append(textwrap.dedent(value))


def check_format(
    original_code: str, formatted_code: str, filename: str = "<string>"
) -> Tuple[bool, str]:
    """Compare dedented literal values using resolved imports and concrete syntax."""
    values = []
    try:
        for source in (original_code, formatted_code):
            context = SourceContext(source, filename)
            collector = _DedentValues(context)
            context.module.visit(collector)
            values.append(collector.values)
    except SyntaxError as error:
        return False, f"Syntax error during validation: {error}"
    if values[0] != values[1]:
        return False, f"Dedented string values changed in {filename}: {values!r}"
    return True, ""
