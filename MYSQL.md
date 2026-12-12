# MySQL backup and import

Run every command on the production server, from the project folder. The stack is
described by `deploy/docker-compose.yml` and reads its settings from `deploy/.env`. Your user must be allowed to run `docker`.

## First-time setup

Create the backup folder and give it to the user who will run the backups:

```sh
sudo install -d -m 700 -o "$USER" -g "$(id -gn)" /opt/edil-bot/backups
```

## Back up now

```sh
make backup-prod
```

This writes a file such as `/opt/edil-bot/backups/edil_bot-2026-12-12_030000.sql.gz`. The bot can keep
running. Only the user who ran the command can read the file.

After a successful backup, backups older than 14 days are deleted. If the backup fails, the command
exits with an error and deletes nothing.

| Variable | Default | Description |
| --- | --- | --- |
| `BACKUP_DIR` | `/opt/edil-bot/backups` | Where backups are written. |
| `BACKUP_RETENTION_DAYS` | `14` | Delete backups older than this many days (at least 1). |

Set them on the command line, not in `deploy/.env`:

```sh
BACKUP_RETENTION_DAYS=30 make backup-prod
```

## Back up every day

Run `crontab -e` as the same user and add this line, replacing `/path/to/edil-bot`:

```cron
0 3 * * * cd /path/to/edil-bot && make backup-prod >> /opt/edil-bot/backups/backup.log 2>&1
```

It runs at 03:00, server time. The next day, check that it worked:

```sh
ls -lh /opt/edil-bot/backups
tail /opt/edil-bot/backups/backup.log
```

These backups are on the same server as the database. They do not protect against losing the server
or its disk, so copy them to another machine from time to time.

## Import a backup

**Importing replaces the current reservations.** Anything recorded since the backup is lost.

1. Choose the file and check that it is not damaged (no output means it is fine):

   ```sh
   BACKUP=/opt/edil-bot/backups/edil_bot-2026-12-12_030000.sql.gz
   gunzip -t "$BACKUP"
   ```

2. Stop the bot, then save the current state in case you need to go back:

   ```sh
   docker compose -f deploy/docker-compose.yml stop bot
   make backup-prod
   ```

3. Import the file. Keep the single quotes: the password is read inside the container.

   ```sh
   gunzip -c "$BACKUP" | docker compose -f deploy/docker-compose.yml exec -T mysql \
     sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -u root "$MYSQL_DATABASE"'
   ```

   No output means it worked. If there is an error, fix the cause and run the import again before
   starting the bot.

4. Check the content:

   ```sh
   echo 'SELECT COUNT(*), MAX(created_at) FROM reservations;' |
     docker compose -f deploy/docker-compose.yml exec -T mysql \
     sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -u root "$MYSQL_DATABASE"'
   ```

5. Start the bot again:

   ```sh
   docker compose -f deploy/docker-compose.yml start bot
   ```

The import only touches the database. Discord threads and WordPress events are not changed.

## Restore on a new server

1. Install Docker, then copy the project folder, its `deploy/.env` and the backup file to the server.
2. Start only MySQL and wait until it is ready. The first start takes a while, and the container is
   reported as healthy before the setup is finished, so wait for a real connection:

   ```sh
   docker compose -f deploy/docker-compose.yml up -d mysql
   until docker compose -f deploy/docker-compose.yml exec -T mysql \
     sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -h 127.0.0.1 -u root -e "SELECT 1"' >/dev/null 2>&1
   do sleep 2; done
   ```

   If this is still waiting after a few minutes, press Ctrl+C and look at
   `docker compose -f deploy/docker-compose.yml logs mysql`.

3. Follow steps 1, 3 and 4 of [Import a backup](#import-a-backup).
4. Start everything with `make run-prod`.
5. Set up the [daily backup](#back-up-every-day) again, including the backup folder.
