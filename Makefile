VENV_DIR := .venv

install:
	uv venv $(VENV_DIR)
	uv pip install -r requirements.txt     

clean:
	rm -rf $(VENV_DIR)
