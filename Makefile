VENV_DIR := .venv

install:
	uv venv $(VENV_DIR)

check:
	uvx ruff format bot/
	uvx ruff check bot/

mypy:
	uv run mypy bot/ $(ARGS)

clean:
	rm -rf $(VENV_DIR)

gitleaks:
	gitleaks detect --report-path gitleaks.json -v

precommit:
	uv run pre-commit install

upgrade:
	uv lock --upgrade
