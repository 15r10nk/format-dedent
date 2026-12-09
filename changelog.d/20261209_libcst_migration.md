### Changed

- Use LibCST for source transformations and import handling, preserving comments,
  parentheses, and line endings without manual source offsets. Python 3.8 uses
  LibCST 1.0.x; newer Python versions use LibCST 1.9 or newer.
- Insert new imports with LibCST, which separates the import block from following
  code with a blank line and can extend existing imports.

### Fixed

- Handle implicitly concatenated strings with different continuation indentation
  and source files using carriage-return line endings.
- Resolve aliased imports and `text=` arguments when formatting dedent calls,
  and leave calls to locally defined functions named `dedent` unchanged.
