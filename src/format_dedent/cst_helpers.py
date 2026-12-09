"""Shared concrete-syntax analysis for source-preserving transformations."""

import re
from typing import Iterator, Optional, Set, Tuple

import libcst as cst
from libcst import metadata
from libcst.helpers import get_full_name_for_node


def parse_module(source: str, filename: str = "<string>") -> cst.Module:
    try:
        module = cst.parse_module(source)
    except cst.ParserSyntaxError as error:
        raise SyntaxError(f"Error parsing {filename}: {error}") from error
    # LibCST's trailing-newline detection only checks LF, although CR is valid.
    return module.with_changes(has_trailing_newline=source.endswith(("\n", "\r")))


def string_argument(call: cst.Call) -> Optional[cst.Arg]:
    """Return a sole literal argument, whether positional or named text."""
    if len(call.args) != 1:
        return None
    arg = call.args[0]
    if arg.star or (arg.keyword is not None and arg.keyword.value != "text"):
        return None
    return arg if isinstance(arg.value, cst.SimpleString) else None


class _StarImports(cst.CSTVisitor):
    found = False

    def visit_ImportStar(self, node: cst.ImportStar) -> None:
        self.found = True


class SourceContext:
    """Resolve syntax, scopes and positions once for a transformation."""

    def __init__(self, source: str, filename: str = "<string>") -> None:
        self.wrapper = metadata.MetadataWrapper(parse_module(source, filename))
        self.module = self.wrapper.module
        self.parents = self.wrapper.resolve(metadata.ParentNodeProvider)
        self.positions = self.wrapper.resolve(metadata.PositionProvider)
        self.qualified_names = self.wrapper.resolve(metadata.QualifiedNameProvider)
        self.scopes = {
            scope
            for scope in self.wrapper.resolve(metadata.ScopeProvider).values()
            if scope is not None
        }
        self.deleted_names = {
            node.value
            for node, expression_context in self.wrapper.resolve(
                metadata.ExpressionContextProvider
            ).items()
            if isinstance(node, cst.Name)
            and expression_context is metadata.ExpressionContext.DEL
        }
        self.lines = re.split(r"\r\n|\r|\n", source)
        stars = _StarImports()
        self.module.visit(stars)
        self.has_star_import = stars.found

    def is_call(self, call: cst.Call, names: Set[str]) -> bool:
        function_name = get_full_name_for_node(call.func)
        if self.has_star_import or (
            function_name and function_name.partition(".")[0] in self.deleted_names
        ):
            return False
        qualified = self.qualified_names.get(call.func, set())
        if callable(qualified):
            qualified = qualified()
        return bool(qualified) and all(name.name in names for name in qualified)

    def name_used(self, name: str) -> bool:
        return self.has_star_import or any(
            any(assignment.name == name for assignment in scope.assignments)
            or any(
                isinstance(access.node, cst.Name) and access.node.value == name
                for access in scope.accesses
            )
            for scope in self.scopes
        )

    def dedent_imports(self) -> Iterator[Tuple[cst.BaseExpression, int]]:
        """Find top-level imports whose names are not rebound in any scope."""
        if self.has_star_import:
            return
        for line in self.module.body:
            if not isinstance(line, cst.SimpleStatementLine):
                continue
            for statement in line.body:
                if isinstance(statement, cst.ImportFrom):
                    if (
                        statement.relative
                        or statement.module is None
                        or get_full_name_for_node(statement.module) != "textwrap"
                        or isinstance(statement.names, cst.ImportStar)
                    ):
                        continue
                    aliases = [
                        alias
                        for alias in statement.names
                        if get_full_name_for_node(alias.name) == "dedent"
                    ]
                elif isinstance(statement, cst.Import):
                    aliases = [
                        alias
                        for alias in statement.names
                        if get_full_name_for_node(alias.name) == "textwrap"
                    ]
                else:
                    continue
                for alias in aliases:
                    name: Optional[str]
                    if alias.asname is not None:
                        asname = alias.asname.name
                        if not isinstance(asname, cst.Name):
                            continue
                        name = asname.value
                    else:
                        name = get_full_name_for_node(alias.name)
                    assert name is not None
                    if name in self.deleted_names:
                        continue
                    assignments = [
                        assignment
                        for scope in self.scopes
                        for assignment in scope.assignments
                        if assignment.name == name
                    ]
                    if (
                        len(assignments) != 1
                        or not isinstance(assignments[0], metadata.ImportAssignment)
                        or assignments[0].node is not statement
                    ):
                        continue
                    expression = (
                        cst.Attribute(cst.Name(name), cst.Name("dedent"))
                        if isinstance(statement, cst.Import)
                        else cst.Name(name)
                    )
                    yield expression, self.positions[statement].end.line

    def protected(self, node: cst.SimpleString) -> bool:
        """Exclude docstrings, annotations, patterns, and compound literals."""
        parent = self.parents.get(node)
        if isinstance(parent, cst.Expr):
            return True
        if isinstance(parent, (cst.Assign, cst.AnnAssign)):
            line = self.parents.get(parent)
            if line is not None and isinstance(self.parents.get(line), cst.Module):
                return True
        if isinstance(parent, cst.Arg):
            call = self.parents.get(parent)
            if isinstance(call, cst.Call) and self.is_call(
                call, {"textwrap.dedent", "inspect.cleandoc"}
            ):
                return True
        current = parent
        while current is not None:
            if isinstance(
                current,
                (cst.ConcatenatedString, cst.FormattedString, cst.Annotation),
            ) or type(current).__name__ in {
                "TemplatedString",
                "TypeAlias",
                "TypeParameters",
                "MatchValue",
                "MatchMapping",
            }:
                return True
            current = self.parents.get(current)
        return False
