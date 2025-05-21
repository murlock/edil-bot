VENV_DIR := .venv

install:
	uv venv $(VENV_DIR)

check:
	uvx ruff format bot/ tests/
	uvx ruff check bot/ tests/

mypy:
	uv run mypy bot/ tests/ $(ARGS)

run:
	uv run -m bot.main $(ARGS)

clean:
	rm -rf $(VENV_DIR)

gitleaks:
	gitleaks detect --report-path gitleaks.json -v

precommit:
	uv run pre-commit install

upgrade:
	uv lock --upgrade
	uv sync --all-groups

test:
	uv run pytest tests/
