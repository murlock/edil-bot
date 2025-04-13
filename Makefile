VENV_DIR := .venv

install:
	uv venv $(VENV_DIR)

check:
	uvx ruff check bot/
	uvx flake8 bot/

black:
	uvx black bot/

clean:
	rm -rf $(VENV_DIR)
