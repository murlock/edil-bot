# edil-bot

Discord bot that announces EDIL openings. Permanents create, edit, tag and cancel events from slash
commands; each event becomes a thread in a forum channel, is stored in MySQL, and is published to one
or two WordPress sites (The Events Calendar).

Built with [py-cord](https://pycord.dev/), `aiohttp`, `aiomysql` and `dateparser`, on Python 3.12+.

## Slash commands

| Command       | Who            | What                                                        |
| ------------- | -------------- | ----------------------------------------------------------- |
| `/hello`      | everyone       | Sanity check, replies with an ephemeral greeting.           |
| `/ouverture`  | permanents     | Announce a new opening (choose the event type, then a form). |
| `/edit`       | permanents     | Edit the reservation of the current thread.                 |
| `/annulation` | permanents     | Cancel the opening of the current thread.                   |
| `/tag`        | permanents     | Add a forum tag to the current thread.                      |

"Permanents" are members holding the role `ROLE_ALLOWED_ID`.

## Overlapping events

When `/ouverture`, or an `/edit` that changes the date or times, targets a slot already taken by another event,
nothing is saved. The bot replies privately with the details of the existing event(s) and a link to their thread,
so that the organisers can talk first, and two buttons: change the request, or save it anyway. The buttons work
for 24 hours, or until the bot restarts.

All event types count. Events less than 1 hour apart count too: an event ending at 17h is reported to one
starting at 17h, 17h30 or 18h. Only events stored by the bot are checked, not those created directly in
WordPress.

## Daily thread wake-up

Every day at 13:00 (Europe/Paris), the bot posts a reminder in the thread of each event taking place exactly
7 days later, and another one, "C'est demain !", in the thread of each event taking place the next day. Both are
posted even if the thread is active. This reopens the thread if Discord archived it, and moves it to the top of
the forum when the forum is sorted by recent activity. Locked threads are skipped.

Each event gets at most these two reminders: none for a date that is already less than 7 days (or 1 day) away
when the event is announced, or when the bot is down at 13:00 that day. An event postponed with `/edit` after a
reminder gets it again, before its new date.

## Project structure

```
bot/
  main.py        # bot, slash commands, modals, entry point (python -m bot.main)
  overlaps.py    # detection of events on, or close to, an already taken slot
  reminders.py   # wake-up of threads 7 days and 1 day before their event
  formatting.py  # French date/time formatting
  forms.py       # Discord views / form helpers
  db.py          # MySQL reservation store (schema is created/migrated at startup)
  wordpress.py   # WordPress REST client, multi-site
scripts/
  wp_event_tool.py  # manual WordPress create/delete smoke test, no Discord
  fake_wordpress.py # fake WordPress API for the dev stack
  backup_db.sh      # production database backup (make backup-prod)
tests/           # pytest suite (test_db.py and test_backup_db.py need Docker)
Dockerfile       # targets: dev, prod (default)
docker-compose.yml       # dev stack: source mounted, auto-reload
deploy/
  docker-compose.yml  # production stack, runs the image published on GHCR
  .env.sample              # copy to deploy/.env on the server
```

## Configuration

Copy `.env.sample` to `.env` and fill it in. For production, copy `deploy/.env.sample` to `deploy/.env`
instead.

| Variable | Required | Description |
| --- | --- | --- |
| `DISCORD_TOKEN` | yes | Bot token. |
| `ROLE_ALLOWED_ID` | yes | Role ID of permanents. The bot refuses to start without it. |
| `EVENTS_CHANNEL_ID` | yes | Forum channel where events are posted. |
| `GUILD_IDS` | no | Comma-separated guild IDs to register commands on (faster than global). |
| `WP_SITE1_URL`, `WP_SITE1_USERNAME`, `WP_SITE1_APP_PASSWORD`, `WP_SITE1_VENUE` | yes | Primary WordPress site. Optional with the dev compose file, see [Fake WordPress](#fake-wordpress). `WP_URL`, `WP_USERNAME`, `WP_APP_PASSWORD`, `WP_VENUE` are accepted as legacy aliases. |
| `WP_SITE2_*` | no | Second WordPress site. Omit `WP_SITE2_URL` to sync to one site only. |
| `WP_VERBOSE` | no | `1`/`true` to trace WordPress HTTP calls. |
| `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` | yes | MySQL connection. Compose sets `DB_HOST=mysql`. |
| `DB_ROOT_PASSWORD` | compose | MySQL root password for the compose `mysql` service. |

## Development

Requires [uv](https://docs.astral.sh/uv/) and Docker.

```sh
uv sync --all-groups   # install dependencies into .venv
make precommit         # install the pre-commit hooks
make run-all           # dev stack (bot + MySQL + fake WordPress), reloads on changes in bot/
make run               # rebuild and restart only the bot
```

Checks:

```sh
make check      # ruff format + ruff check + mypy + pylint
make linters    # mypy + pylint
make tests      # all tests except the DB integration tests
make tests-db   # full suite, starts a throwaway MySQL 8.4 container (needs Docker)
make wp-smoke ARGS="--site site1"   # create then delete a real WordPress event
```

### Fake WordPress

The dev stack includes `scripts/fake_wordpress.py`, a small in-house copy of the events API (create,
read, list, update, delete). The bot uses it for both sites unless `WP_SITE1_URL` / `WP_SITE2_URL` are set
in `.env`. Any credentials are accepted, and events are kept in the `fake-wordpress` Docker volume.

```sh
# list upcoming events (add ?start_date=2000-01-01 to include past ones)
curl http://localhost:8180/site1/wp-json/tribe/events/v1/events
# run a script against the fake; set both URLs, so that none from .env is used
WP_SITE1_URL=http://localhost:8180/site1 WP_SITE2_URL=http://localhost:8180/site2 make wp-smoke
```

## Production

The default `Dockerfile` target `prod` contains only the runtime dependencies and `bot/`. It runs as a
non-root user without `uv`.

```sh
make push       # build the prod image and push registry.murlock.org/edil-bot:latest
make run-prod   # docker compose -f deploy/docker-compose.yml up -d, then follow bot logs
make backup-prod   # dump the database to /opt/edil-bot/backups
```

The stack runs `ghcr.io/murlock/edil-bot:1.0.0`; set `BOT_IMAGE` in `deploy/.env` to run another version.

`deploy/docker-compose.yml` needs `DB_PASSWORD` and `DB_ROOT_PASSWORD` set in `deploy/.env`. MySQL data lives in
`/opt/edil-bot/mysql` and the MySQL port is not published on the host. The bot container runs with a
read-only filesystem and all capabilities dropped.

See [MYSQL.md](MYSQL.md) for the daily backup setup and how to import a backup.

CI (`.github/workflows/`) runs lint, mypy and the full test suite, and publishes images to GHCR on
pushes to `main` and on `v*.*.*` tags.
