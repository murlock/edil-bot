#!/usr/bin/env bash
# Dump the production database to a compressed, dated file. See MYSQL.md.
#
# Optional environment variables:
#   BACKUP_DIR             destination folder (default: /opt/edil-bot/backups)
#   BACKUP_RETENTION_DAYS  delete backups older than this many days (default: 14)
#   BACKUP_COMPOSE_FILE    compose file of the stack (default: deploy/docker-compose.yml)
set -euo pipefail
umask 077

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
backup_dir="${BACKUP_DIR:-/opt/edil-bot/backups}"
retention_days="${BACKUP_RETENTION_DAYS-14}"
compose_file="${BACKUP_COMPOSE_FILE:-$repo_dir/deploy/docker-compose.yml}"

if [[ ! "$retention_days" =~ ^[1-9][0-9]*$ ]]; then
    echo "BACKUP_RETENTION_DAYS must be a whole number of days, at least 1 (got '$retention_days')" >&2
    exit 2
fi

mkdir -p "$backup_dir"
target="$backup_dir/edil_bot-$(date +%Y-%m-%d_%H%M%S).sql.gz"
partial="$target.partial"
trap 'rm -f "$partial"' EXIT

# The single quotes are intended: the variables are expanded inside the container, so the
# password never appears on the host. --single-transaction gives a consistent snapshot
# without locking the tables the bot is using.
# shellcheck disable=SC2016
dump_command='MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysqldump -u root --single-transaction "$MYSQL_DATABASE"'

if ! docker compose -f "$compose_file" exec -T mysql sh -c "$dump_command" </dev/null | gzip >"$partial"; then
    echo "Backup failed, existing backups were left untouched" >&2
    exit 1
fi

# The final name only ever appears on a complete dump.
mv "$partial" "$target"
echo "Backup written to $target"

find "$backup_dir" -maxdepth 1 -type f -name 'edil_bot-*.sql.gz' -mmin "+$((retention_days * 24 * 60))" -delete
