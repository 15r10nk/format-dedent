"""AST helper functions for analyzing Python code."""

import ast
from typing import List, Optional, Set


def find_dedent_strings(tree: ast.AST) -> List[ast.Constant]:
    """Find textwrap.dedent() calls with literal string arguments."""
    dedent_strings = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue

        # Check if this is a call to textwrap.dedent or just dedent
        is_dedent = False

        if isinstance(node.func, ast.Attribute):
            # textwrap.dedent() form
            if (
                node.func.attr == "dedent"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "textwrap"
            ):
                is_dedent = True
        elif isinstance(node.func, ast.Name):
            # dedent() form (imported directly)
            if node.func.id == "dedent":
                is_dedent = True

        if not is_dedent:
            continue

        arg: Optional[ast.expr]
        if node.args:
            arg = node.args[0]
        else:
            arg = next((kw.value for kw in node.keywords if kw.arg == "text"), None)
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            dedent_strings.append(arg)

    return dedent_strings


def add_parent_info(tree: ast.AST) -> None:
    """Add parent attribute to every node in the AST."""
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            child.parent = parent  # type: ignore[attr-defined]


def is_module_level_assignment(node: ast.Constant) -> bool:
    """Check if a string constant is a direct value of a module-level assignment."""
    if not hasattr(node, "parent"):
        return False

    parent = node.parent  # type: ignore[attr-defined]

    # Check if parent is Assign or AnnAssign and node is the direct value
    if isinstance(parent, (ast.Assign, ast.AnnAssign)):
        if parent.value is node:
            # Check if the assignment's parent is ast.Module (module level)
            if hasattr(parent, "parent"):
                assignment_parent = parent.parent  # type: ignore[attr-defined]
                return isinstance(assignment_parent, ast.Module)
    return False


def is_in_dedent_call(node: ast.Constant, names: set, modules: set) -> bool:
    """Check if a string constant is inside a dedent() call."""
    if not hasattr(node, "parent"):
        return False

    parent = node.parent  # type: ignore[attr-defined]

    if isinstance(parent, ast.keyword) and parent.arg == "text":
        parent = parent.parent  # type: ignore[attr-defined]
    elif (
        not isinstance(parent, ast.Call)
        or not parent.args
        or parent.args[0] is not node
    ):
        return False

    if isinstance(parent, ast.Call):
        func = parent.func
        # Check for dedent() or textwrap.dedent()
        if isinstance(func, ast.Name) and func.id in names:
            return True
        if (
            isinstance(func, ast.Attribute)
            and func.attr in {"dedent", "cleandoc"}
            and isinstance(func.value, ast.Name)
            and func.value.id in modules
        ):
            return True
    return False


def is_in_fstring(node: ast.Constant) -> bool:
    """Check if a string constant is inside an f-string."""
    if not hasattr(node, "parent"):
        return False

    # Walk up to check if any parent is a JoinedStr (f-string)
    current = node
    while hasattr(current, "parent"):
        current = current.parent  # type: ignore[attr-defined]
        if (
            isinstance(current, ast.JoinedStr)
            or type(current).__name__ == "TemplateStr"
        ):
            return True
    return False


def find_multiline_strings(tree: ast.AST) -> List[ast.Constant]:
    """Find multiline string literals that are not already in dedent() calls."""
    # Add parent information to all nodes
    add_parent_info(tree)
    names = {"dedent", "cleandoc"}
    modules = {"textwrap", "inspect"}
    protected: Set[ast.AST] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module in {"textwrap", "inspect"}:
            names.update(
                alias.asname or alias.name
                for alias in node.names
                if alias.name in {"dedent", "cleandoc"}
            )
        elif isinstance(node, ast.Import):
            modules.update(
                alias.asname or alias.name
                for alias in node.names
                if alias.name in {"textwrap", "inspect"}
            )
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            protected.add(node.value)
        elif isinstance(node, (ast.AnnAssign, ast.arg)) and node.annotation:
            protected.update(ast.walk(node.annotation))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.returns:
            protected.update(ast.walk(node.returns))
        elif type(node).__name__ in {"TypeAlias", "MatchValue", "MatchMapping"}:
            protected.update(ast.walk(node))

    multiline_strings = []
    for node in ast.walk(tree):
        # Check if this is a string constant that spans multiple lines
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and node.lineno != node.end_lineno
        ):
            # Skip if:
            # 1. Inside an f-string (can't wrap f-strings with dedent)
            # 2. Already in a dedent() call
            # 3. Direct value of a module-level assignment
            if (
                not is_in_fstring(node)
                and not is_in_dedent_call(node, names, modules)
                and not is_module_level_assignment(node)
                and node not in protected
            ):
                multiline_strings.append(node)

    return multiline_strings
