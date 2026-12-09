"""Add dedent() calls to multiline strings."""

import ast
import io
import textwrap
import tokenize

from .ast_helpers import find_multiline_strings


def name_is_bound(tree, name, ignored_alias=None):
    """Conservatively detect bindings in any scope, except the reused import."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            if node.id == name:
                return True
        elif isinstance(node, ast.arg) and node.arg == name:
            return True
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.name == name:
                return True
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                if alias is ignored_alias:
                    continue
                bound_name = alias.asname or (
                    alias.name.partition(".")[0]
                    if isinstance(node, ast.Import)
                    else alias.name
                )
                if bound_name in {name, "*"}:
                    return True
        elif isinstance(node, ast.ExceptHandler) and node.name == name:
            return True
        elif type(node).__name__ in {"MatchAs", "MatchStar", "MatchMapping"}:
            if (
                getattr(node, "name", None) == name
                or getattr(node, "rest", None) == name
            ):
                return True
    return False


def use_dedent_keyword(source: str, filename: str) -> str:
    """Use the parameter name for literal arguments of imported dedent calls."""
    tree = ast.parse(source, filename=filename)
    names = {}
    for statement in tree.body:
        if (
            isinstance(statement, ast.ImportFrom)
            and statement.module == "textwrap"
            and statement.level == 0
        ):
            names.update(
                {
                    (alias.asname or alias.name): (statement.end_lineno, alias)
                    for alias in statement.names
                    if alias.name == "dedent"
                }
            )
        elif isinstance(statement, ast.Import):
            names.update(
                {
                    f"{alias.asname or alias.name}.dedent": (
                        statement.end_lineno,
                        alias,
                    )
                    for alias in statement.names
                    if alias.name == "textwrap"
                }
            )

    safe_names = {}
    for callable_name, (import_end, imported_alias) in names.items():
        name = callable_name.partition(".")[0]
        if not name_is_bound(tree, name, imported_alias):
            safe_names[callable_name] = import_end
    if not safe_names:
        return source

    line_positions = [0]
    for line in io.StringIO(source):
        line_positions.append(line_positions[-1] + len(line.encode("utf-8")))
    source_bytes = source.encode("utf-8")
    positions = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or len(node.args) != 1 or node.keywords:
            continue
        arg = node.args[0]
        if not isinstance(arg, ast.Constant) or not isinstance(arg.value, str):
            continue
        if arg.lineno == arg.end_lineno:
            continue
        if isinstance(node.func, ast.Name):
            callable_name = node.func.id
        elif isinstance(node.func, ast.Attribute) and isinstance(
            node.func.value, ast.Name
        ):
            callable_name = f"{node.func.value.id}.{node.func.attr}"
        else:
            continue
        import_end = safe_names.get(callable_name)
        if import_end is None or node.lineno <= import_end:
            continue
        position = line_positions[arg.lineno - 1] + arg.col_offset
        assert node.func.end_lineno is not None
        assert node.func.end_col_offset is not None
        call_end = line_positions[node.func.end_lineno - 1] + node.func.end_col_offset
        if source_bytes[call_end:position].strip() == b"(":
            positions.append(position)
    result = bytearray(source_bytes)
    for position in sorted(positions, reverse=True):
        result[position:position] = b"text="
    return result.decode("utf-8")


def add_dedent(source: str, filename: str = "<string>") -> str:
    """
    Add dedent() calls to multiline strings where dedent(str) == str.

    This wraps multiline strings with textwrap.dedent() when they would
    benefit from it (i.e., when dedenting would not change the string).
    Also adds the necessary import if not present.

    Args:
        source: Python source code as a string
        filename: Optional filename for error messages (default: "<string>")

    Returns:
        The modified source code with dedent() calls added
    """
    source_lines = io.StringIO(source).readlines()

    # Parse the AST
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError as e:
        raise SyntaxError(f"Error parsing {filename}: {e}") from e

    # Find multiline strings not already in dedent() calls
    multiline_strings = find_multiline_strings(tree)

    if not multiline_strings:
        return source

    # Check which strings would benefit from dedent
    strings_to_wrap = []
    for node in multiline_strings:
        original = node.value
        assert isinstance(original, str)
        dedented = textwrap.dedent(original)
        # Only wrap if dedenting doesn't change the string
        if original == dedented:
            strings_to_wrap.append(node)

    if not strings_to_wrap:
        return source

    dedent_callable = None
    for import_node in tree.body:
        if (
            isinstance(import_node, ast.ImportFrom)
            and import_node.module == "textwrap"
            and import_node.level == 0
        ):
            for alias in import_node.names:
                if alias.name == "dedent":
                    dedent_callable = alias.asname or alias.name
                    break
        elif isinstance(import_node, ast.Import):
            for alias in import_node.names:
                if alias.name == "textwrap":
                    dedent_callable = f"{alias.asname or alias.name}.dedent"
                    break
        if dedent_callable is not None:
            name = dedent_callable.partition(".")[0]
            if not name_is_bound(tree, name, alias):
                import_end = import_node.end_lineno
                break
            dedent_callable = None

    needs_dedent_import = dedent_callable is None
    if needs_dedent_import:
        dedent_callable = "dedent"
        if name_is_bound(tree, dedent_callable) or any(
            isinstance(node, ast.Name) and node.id == dedent_callable
            for node in ast.walk(tree)
        ):
            return source
    else:
        assert import_end is not None
        strings_to_wrap = [node for node in strings_to_wrap if node.lineno > import_end]

    # Sort by position (reverse order so we can replace from bottom to top)
    strings_to_wrap = sorted(
        strings_to_wrap, key=lambda n: (n.lineno, n.col_offset), reverse=True
    )

    # Pre-calculate cumulative line positions for O(n) lookups instead of O(n²)
    line_positions = [0]
    for line in source_lines:
        line_positions.append(line_positions[-1] + len(line.encode("utf-8")))

    # Convert source to list of characters for easier manipulation
    source_chars = list(source.encode("utf-8"))

    # Wrap each string with dedent()
    for node in strings_to_wrap:
        start_line = node.lineno - 1
        assert node.end_lineno is not None
        assert node.end_col_offset is not None
        end_line = node.end_lineno - 1

        # Calculate positions using pre-calculated line positions
        start_pos = line_positions[start_line] + node.col_offset
        end_pos = line_positions[end_line] + node.end_col_offset

        # Get the original string literal
        original_literal = bytes(source_chars[start_pos:end_pos]).decode("utf-8")
        if not original_literal.startswith(('"""', "'''")):
            continue
        tokens = list(tokenize.generate_tokens(io.StringIO(original_literal).readline))
        if sum(token.type == tokenize.STRING for token in tokens) != 1:
            continue

        # Wrap with the dedent name provided by the existing imports
        wrapped = f"{dedent_callable}({original_literal})"

        # Replace in source
        source_chars[start_pos:end_pos] = wrapped.encode("utf-8")

    result = bytes(source_chars).decode("utf-8")
    if result == source:
        return source

    # Add import if needed
    if needs_dedent_import:
        # Find the right place to add the import (after any docstring, before other code)
        lines = io.StringIO(result).readlines()
        insert_pos = 0

        # Skip shebang and encoding declarations
        for i, line in enumerate(lines):
            if line.startswith("#"):
                insert_pos = i + 1
            else:
                break

        for index, statement in enumerate(tree.body):
            is_docstring = (
                index == 0 and ast.get_docstring(tree, clean=False) is not None
            )
            is_future = (
                isinstance(statement, ast.ImportFrom)
                and statement.module == "__future__"
            )
            if not (is_docstring or is_future):
                break
            assert statement.end_lineno is not None
            insert_pos = statement.end_lineno

        # Insert the import
        import_line = "from textwrap import dedent\n"
        if insert_pos < len(lines):
            lines.insert(insert_pos, import_line)
        else:
            lines.append(import_line)

        result = "".join(lines)

    try:
        compile(result, filename, "exec")
    except SyntaxError:
        return source
    return result
