VENV_DIR := .venv

install:
	uv venv $(VENV_DIR)

check: uvx pylint

uvx:
	uvx ruff format bot/ tests/
	uvx ruff check bot/ tests/

mypy:
	uv run mypy bot/ tests/ $(ARGS)

pylint:
	uv run pylint bot/ tests/

run:
	docker compose build
	docker compose up --force-recreate

clean:
	rm -rf $(VENV_DIR)

gitleaks:
	gitleaks detect --report-path gitleaks.json -v

precommit:
	uv run pre-commit install

upgrade:
	uv lock --upgrade
	uv sync --all-groups

push:
	docker build -t registry.murlock.org/edil-bot:latest .
	docker push registry.murlock.org/edil-bot:latest

.PHONY: tests

tests:
	uv run pytest tests/

# Manual WordPress event create/delete smoke test, no Discord involved.
# e.g. `make wp-smoke ARGS="--site site1"`
wp-smoke:
	uv run python -m scripts.wp_event_tool smoke $(ARGS)
