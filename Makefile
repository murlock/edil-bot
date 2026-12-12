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

run-all:
	docker compose build
	docker compose up --force-recreate -d
	docker compose logs -f

run:
	docker compose build bot
	docker compose up --force-recreate -d bot
	docker compose logs -f

# Production stack (prod image, no source mount, MySQL not exposed on the host).
run-prod:
	docker compose -f deploy/docker-compose.yml up -d
	docker compose -f deploy/docker-compose.yml logs -f bot

# Dump the production database to /opt/edil-bot/backups (see MYSQL.md).
backup-prod:
	./scripts/backup_db.sh

clean:
	rm -rf $(VENV_DIR)

gitleaks:
	gitleaks detect --report-path gitleaks.json -v

precommit:
	uv run pre-commit install

upgrade: outdated
	uv lock --upgrade
	uv sync --all-groups

outdated:
	uv tree --outdated --depth 1

push:
	docker build --target prod -t registry.murlock.org/edil-bot:latest .
	docker push registry.murlock.org/edil-bot:latest

.PHONY: tests tests-db

# Quick run: everything except the DB integration tests (no Docker needed).
tests:
	uv run pytest tests/ --ignore=tests/test_db.py --ignore=tests/test_backup_db.py $(ARGS)

# Full run: all tests, including tests/test_db.py and tests/test_backup_db.py, which start
# throwaway MySQL 8.4 containers (requires a running Docker daemon). -rs prints skip reasons.
tests-db:
	uv run pytest tests/ $(ARGS)

# Manual WordPress event create/delete smoke test, no Discord involved.
# e.g. `make wp-smoke ARGS="--site site1"`
wp-smoke:
	uv run python -m scripts.wp_event_tool smoke $(ARGS)
