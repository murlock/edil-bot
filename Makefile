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

.PHONY: tests

tests:
	uv run pytest tests/
