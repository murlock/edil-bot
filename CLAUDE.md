# Python guidelines

## Tooling

Always run project tools through `uv run` (or `uvx` for ruff, which is not a project dependency).

```sh
uvx ruff format bot/ tests/           # format (line length 112 from pyproject.toml)
uvx ruff check bot/ tests/            # lint: unused imports, pyflakes rules
uv run mypy <file1.py> [file2.py ...] # type-check the edited files
uv run pylint <file1.py> [...]        # style and design checks
uv run pytest path/to/test_file.py    # run tests
```

Use `make check` / `make mypy` / `make pylint` / `make tests` where they exist.

## Compatibility

Code must work on Python 3.12+ (project `requires-python = ">=3.12"`).

## Code style

* Do not prefix ordinary local variables with `_`. Bare `_` is only for throwaway values.
* Add type hints to all function parameters and return types.
* Run `uvx ruff format` and `uvx ruff check` on every changed Python file.
* Remove unused imports when code is deleted or modified (ruff reports them).

## Typing

* Prefer precise types over `Any`, `object`, or untyped containers. Use generics for collections.
* Validate values from JSON, HTTP, environment variables and other untyped sources at the boundary.
* Use `isinstance` checks, typed protocols or dataclasses instead of `hasattr`.
* Model distinct states with dataclasses, enums or unions instead of nullable fields where possible.
* Use `MyType | None`, not `Optional[MyType]`.
* Avoid `cast`, `# type: ignore` and `Any`. When unavoidable, keep them local and document why they are safe.

## Type checking and linting

* After editing a Python file, run `uv run mypy` on that file path explicitly, even if it is listed in `[tool.mypy].exclude`.
* Fix mypy errors on lines you modified. Pre-existing errors elsewhere: report them with file and line, do not fix them as part of the task.
* If an edited file is in `[tool.mypy].exclude` and now type-checks cleanly, remove it from the exclusion list.
* Run `uv run pylint` on edited files. Fix new warnings on modified lines; report the rest.
* Whenever you update code, run the tests AND pylint before reporting the work as done. Run `uv run pytest` for the affected test files and `uv run pylint` on the edited files.

## Dates and HTTP

* Use `datetime` and `zoneinfo`. Do not use `pytz` in new code.
* Use `aiohttp` rather than `requests` in new code. Do not block the event loop.

## Testing

* Use pytest-style, function-based tests in files named `test_*.py`. No `unittest.TestCase`, no test classes.
* Mock async HTTP with `aioresponses`.
