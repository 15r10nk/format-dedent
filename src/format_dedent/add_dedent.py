"""Public helpers for adding dedent() calls and literal keyword arguments."""

from .formatter import transform_source


def add_dedent(source: str, filename: str = "<string>") -> str:
    """Wrap eligible multiline literals without changing their runtime value."""
    return transform_source(source, filename, add=True, format_strings=False)


def use_dedent_keyword(source: str, filename: str = "<string>") -> str:
    """Pass literal arguments to imported dedent functions using text=."""
    return transform_source(source, filename, format_strings=False, keyword=True)
