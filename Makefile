VENV_DIR := .venv

install:
	uv venv $(VENV_DIR)

check:
	uvx ruff check bot/
	uvx flake8 bot/

mypy:
	uv run mypy bot/ $(ARGS)

black:
	uvx black bot/

clean:
	rm -rf $(VENV_DIR)
