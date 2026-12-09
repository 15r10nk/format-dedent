### Added

- Add `--line-length` to reduce string content indentation on long lines,
  accounting for the width of escape sequences in the source.
- Add `--keyword-argument` to pass literal strings to `textwrap.dedent()` as
  `text=...`. Format existing `dedent(text=...)` calls as well.

### Fixed

- Keep PyPy support by checking name conflicts with the AST instead of the
  CPython-only `symtable` module.
- Preserve docstrings and place new imports after `__future__` imports when
  adding `dedent()` calls.
- Handle UTF-8 source positions correctly and respect Python source encoding
  declarations when reading and writing files.
- Avoid wrapping protected strings, unsupported literal forms, and names that
  conflict with the required import. Skip formatting replacements that would
  change the dedented string value.
