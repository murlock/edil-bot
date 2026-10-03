# TODO: Dependency updates

Update runtime and dev dependencies. Do minor and patch updates first, then major versions. Run the tests after each bump and fix or revert before moving on.

Run every project tool through `uv run`. Lint and format with `uvx ruff`.

## Baseline

- [ ] Run `uv run pytest` and record the result, so regressions can be told apart from existing failures.
- [ ] Run `uv tree --outdated --depth 1` and save the output.

## Phase 1: Minor and patch updates

Each item: update the lock file, run `uv run pytest`, and commit if green.

### Runtime

- [ ] Remove the `asyncio` backport from `dependencies` in `pyproject.toml`. Python 3.12 provides it in the standard library, and the PyPI package can shadow it. Run the tests.
- [ ] `cryptography` 50.0.1 → 50.0.2
- [ ] `dateparser` 1.4.2 → 1.4.3
- [ ] `python-dotenv` 1.1.1 → 1.2.4 (minor)
- [ ] `aiohttp` 3.12.13 → 3.14.3 (minor). Check the tests that use `aioresponses` and `pytest-aiohttp`.
- [ ] `py-cord` 2.7.2 → 2.8.1 (minor). This package provides the `discord` module that causes the `get_event_loop` DeprecationWarning. Check whether the warning is gone.

### Dev

- [ ] `watchfiles` 1.2.0 → 1.3.0
- [ ] `pytest-aiohttp` 1.1.0 → 1.1.1
- [ ] `testcontainers[mysql]` — check for a newer release and update if one exists

### Phase 1 wrap-up

- [ ] Run `uvx ruff format --check bot/ tests/` and `uvx ruff check bot/ tests/`.
- [ ] Run `uv run mypy bot/ tests/` (or the `make mypy` target) and compare with the baseline.
- [ ] Run `uv run pylint bot/ tests/` and compare with the baseline.
- [ ] Run `uv run pytest` once more on the full set.

## Phase 2: Major versions

Do one at a time. Each item: update, read the changelog for breaking changes, fix the code, run the tests, and commit separately.

- [ ] `pytest` 8.4.1 → 9.x. Read the release notes first. Check `pytest-aiohttp` compatibility.
- [ ] `pytest-aiohttp` — update to the version that matches the new pytest, if needed.
- [ ] `mypy` 1.16.1 → 2.x. Check for new errors and fix those on modified lines only, as described in `CLAUDE.md`.
- [ ] `pylint` 3.3.7 → 4.x. Check for new warnings on modified lines.
- [ ] `py-cord` — confirm it is on the latest 2.x, since a 3.x release does not exist yet.
- [ ] `asyncio` — no action needed once it is removed in Phase 1.

## Done when

- [ ] `uv tree --outdated --depth 1` shows no unexpected outdated packages.
- [ ] `uv run pytest` passes.
- [ ] `uvx ruff check` and `uv run mypy` show no new issues on the changed files.
- [ ] The `get_event_loop` DeprecationWarning is gone, or its cause is documented.
