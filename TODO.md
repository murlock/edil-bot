# TODO: Dependency updates

Update runtime and dev dependencies. Do minor and patch updates first, then major versions. Run the tests after each bump and fix or revert before moving on.

Run every project tool through `uv run`. Lint and format with `uvx ruff`.

## Baseline

- [x] Run `uv run pytest` and record the result, so regressions can be told apart from existing failures.
- [x] Run `uv tree --outdated --depth 1` and save the output.

## Phase 1: Minor and patch updates

Each item: update the lock file, run `uv run pytest`, and commit if green.

### Runtime

- [x] Remove the `asyncio` backport from `dependencies` in `pyproject.toml`. Python 3.12 provides it in the standard library, and the PyPI package can shadow it. Run the tests.
- [x] `cryptography` 50.0.1 → 50.0.2
- [x] `dateparser` 1.4.2 → 1.5.0 (minor)
- [x] `python-dotenv` 1.1.1 → 1.2.4 (minor)
- [x] `aiohttp` 3.12.13 → 3.14.5 (minor). Check the tests that use `pytest-aiohttp`.
  - New DeprecationWarning: `aiohttp.BasicAuth` (`bot/wordpress.py:31`) is removed in aiohttp 4.0; switch to `aiohttp.encode_basic_auth()`.
- [x] `py-cord` 2.7.2 → 2.8.1 (minor). This package provides the `discord` module that causes the `get_event_loop` DeprecationWarning. Check whether the warning is gone.
  - Not gone: it moved to `discord/utils.py:1688`. It is triggered by creating `discord.Bot()` at import time in `bot/main.py` with no running loop; harmless on 3.12, py-cord avoids it on 3.14.
  - 2.8.1 types `SlashCommand.callback` with an unbound TypeVar and `Select.values` as `list | None`; tests now call `main.<command>(ctx, ...)` instead of `.callback(...)`.

### Dev

- [x] `watchfiles` 1.2.0 → 1.3.0
- [x] `pytest-aiohttp` 1.1.0 → 1.1.1
- [x] `testcontainers[mysql]` — 4.15.0 is the latest; nothing to do unless a newer release appears

### Phase 1 wrap-up

- [x] Run `uvx ruff format --check bot/ tests/` and `uvx ruff check bot/ tests/`.
  - `ruff check` clean. `ruff format --check` flags `tests/conftest.py` (pre-existing): the `isort` pre-commit hook and ruff format disagree on a long import.
- [x] Run `uv run mypy bot/ tests/` (or the `make mypy` target) and compare with the baseline.
  - Same as baseline: 3 pre-existing errors in `/hello`, `bot/main.py:152` and `:155`.
- [x] Run `uv run pylint bot/ tests/` and compare with the baseline.
  - Same as baseline (9.85/10).
- [x] Run `uv run pytest` once more on the full set.
  - 96 passed, including `tests/test_db.py`.

## Phase 2: Major versions

Do one at a time. Each item: update, read the changelog for breaking changes, fix the code, run the tests, and commit separately.

- [ ] `pytest` 8.4.1 → 9.2.0. Read the release notes first. Check `pytest-aiohttp` compatibility.
- [ ] `pytest-aiohttp` — update to the version that matches the new pytest, if needed.
- [ ] `mypy` 1.16.1 → 2.4.1. Check for new errors and fix those on modified lines only, as described in `CLAUDE.md`.
- [ ] `pylint` 3.3.7 → 4.1.3. Check for new warnings on modified lines.
- [ ] `py-cord` — confirm it is on the latest 2.x, since a 3.x release does not exist yet.
- [x] `asyncio` — removed in Phase 1; nothing to do.

## Done when

- [ ] `uv tree --outdated --depth 1` shows no unexpected outdated packages.
- [ ] `uv run pytest` passes.
- [ ] `uvx ruff check` and `uv run mypy` show no new issues on the changed files.
- [ ] The `get_event_loop` DeprecationWarning is gone, or its cause is documented.
