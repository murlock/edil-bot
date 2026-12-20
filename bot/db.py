import asyncio
import datetime
import logging
from dataclasses import dataclass

import aiomysql

logging.basicConfig(level=logging.INFO)


def _to_time(value: datetime.timedelta | datetime.time | None) -> datetime.time | None:
    """aiomysql reads TIME columns back as `timedelta`, not `time`; normalize it."""
    if value is None or isinstance(value, datetime.time):
        return value
    total_seconds = int(value.total_seconds())
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return datetime.time(hour=hours, minute=minutes, second=seconds)


@dataclass
class Reservation:  # pylint: disable=too-many-instance-attributes
    author_id: int
    author_name: str
    event_title: str
    event_type: str
    event_date: datetime.date | None
    start_time: datetime.time | None
    end_time: datetime.time | None
    comment: str


class ReservationStore:
    """MySQL-backed persistence for the thread <-> WordPress event mapping.

    Keeping this out of process memory means reservations survive a bot restart:
    `/annulation` stays usable, and we don't end up with WordPress events nobody
    can clean up through the bot anymore.
    """

    def __init__(self, host: str, port: int, user: str, password: str, database: str) -> None:
        self._host = host
        self._port = port
        self._user = user
        self._password = password
        self._database = database
        self._pool: aiomysql.Pool | None = None
        self._connect_lock = asyncio.Lock()

    async def connect(self) -> None:
        """Create the connection pool and ensure the schema exists. Safe to call more than once."""
        await self._get_pool()

    async def ping(self) -> None:
        """Raise if the database is unreachable. Connects first if no pool exists yet."""
        pool = await self._get_pool()
        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute("SELECT 1")

    async def close(self) -> None:
        if self._pool is None:
            return
        self._pool.close()
        await self._pool.wait_closed()
        self._pool = None

    async def _ensure_schema(self, pool: aiomysql.Pool) -> None:
        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS reservations (
                        thread_id BIGINT UNSIGNED NOT NULL PRIMARY KEY,
                        author_id BIGINT UNSIGNED NOT NULL,
                        author_name VARCHAR(255) NOT NULL DEFAULT '',
                        event_title VARCHAR(255) NOT NULL DEFAULT '',
                        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                # Migration for tables created before author_name/event_title existed
                # (kept purely for debugging/audit purposes, not used for any logic).
                # MySQL (unlike MariaDB) has no "ADD COLUMN IF NOT EXISTS", so check first.
                await cur.execute(
                    """
                    SELECT COLUMN_NAME FROM information_schema.columns
                    WHERE table_schema = %s AND table_name = 'reservations'
                    """,
                    (self._database,),
                )
                existing_columns = {row[0] for row in await cur.fetchall()}
                for column in ("author_name", "event_title", "event_type"):
                    if column not in existing_columns:
                        await cur.execute(
                            f"ALTER TABLE reservations ADD COLUMN {column} VARCHAR(255) NOT NULL DEFAULT ''"
                        )
                if "comment" not in existing_columns:
                    # MySQL rejects a literal DEFAULT on TEXT columns; a parenthesized
                    # expression default is the documented workaround (8.0.13+).
                    await cur.execute("ALTER TABLE reservations ADD COLUMN comment TEXT NOT NULL DEFAULT ('')")
                for column, column_type in (
                    ("event_date", "DATE"),
                    ("start_time", "TIME"),
                    ("end_time", "TIME"),
                ):
                    if column not in existing_columns:
                        await cur.execute(f"ALTER TABLE reservations ADD COLUMN {column} {column_type} NULL")

                await cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS wp_events (
                        thread_id BIGINT UNSIGNED NOT NULL,
                        site_key VARCHAR(32) NOT NULL,
                        event_id BIGINT UNSIGNED NOT NULL,
                        PRIMARY KEY (thread_id, site_key)
                    )
                    """
                )

                # Migration from the single-site schema: reservations.event_id used to hold
                # the (only) WordPress event id directly. Multi-site support moved that into
                # wp_events (one row per thread/site), so backfill any leftover data under
                # site_key='site1' and drop the now-unused column.
                if "event_id" in existing_columns:
                    await cur.execute(
                        """
                        INSERT IGNORE INTO wp_events (thread_id, site_key, event_id)
                        SELECT thread_id, 'site1', event_id FROM reservations WHERE event_id IS NOT NULL
                        """
                    )
                    await cur.execute("ALTER TABLE reservations DROP COLUMN event_id")

    async def _get_pool(self) -> aiomysql.Pool:
        """Return the pool, connecting on first use.

        Connecting lazily (instead of only once at startup) lets the bot recover when
        MySQL was not ready yet at boot: the next command simply retries the connection.
        """
        if self._pool is not None:
            return self._pool
        async with self._connect_lock:
            # Another caller may have connected while we waited for the lock.
            if self._pool is not None:
                return self._pool
            pool = await aiomysql.create_pool(
                host=self._host,
                port=self._port,
                user=self._user,
                password=self._password,
                db=self._database,
                autocommit=True,
            )
            try:
                await self._ensure_schema(pool)
            except BaseException:
                # Only publish the pool once the schema is in place, so a failed
                # migration is retried on the next call instead of being skipped.
                pool.close()
                await pool.wait_closed()
                raise
            self._pool = pool
            return pool

    async def save(self, thread_id: int, reservation: Reservation) -> None:
        pool = await self._get_pool()
        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO reservations (
                        thread_id, author_id, author_name, event_title, event_type,
                        event_date, start_time, end_time, comment
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) AS new
                    ON DUPLICATE KEY UPDATE
                        author_id = new.author_id,
                        author_name = new.author_name,
                        event_title = new.event_title,
                        event_type = new.event_type,
                        event_date = new.event_date,
                        start_time = new.start_time,
                        end_time = new.end_time,
                        comment = new.comment
                    """,
                    (
                        thread_id,
                        reservation.author_id,
                        reservation.author_name,
                        reservation.event_title,
                        reservation.event_type,
                        reservation.event_date,
                        reservation.start_time,
                        reservation.end_time,
                        reservation.comment,
                    ),
                )

    async def get(self, thread_id: int) -> Reservation | None:
        pool = await self._get_pool()
        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    SELECT author_id, author_name, event_title, event_type, event_date, start_time, end_time, comment
                    FROM reservations WHERE thread_id = %s
                    """,
                    (thread_id,),
                )
                row = await cur.fetchone()
                if row is None:
                    return None
                return Reservation(
                    author_id=row[0],
                    author_name=row[1],
                    event_title=row[2],
                    event_type=row[3],
                    event_date=row[4],
                    start_time=_to_time(row[5]),
                    end_time=_to_time(row[6]),
                    comment=row[7],
                )

    async def list_between(self, start: datetime.date, end: datetime.date) -> dict[int, Reservation]:
        """Return {thread_id: reservation} for events dated from `start` to `end`, both included."""
        pool = await self._get_pool()
        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    SELECT thread_id, author_id, author_name, event_title, event_type,
                           event_date, start_time, end_time, comment
                    FROM reservations WHERE event_date BETWEEN %s AND %s
                    ORDER BY event_date, start_time
                    """,
                    (start, end),
                )
                return {
                    row[0]: Reservation(
                        author_id=row[1],
                        author_name=row[2],
                        event_title=row[3],
                        event_type=row[4],
                        event_date=row[5],
                        start_time=_to_time(row[6]),
                        end_time=_to_time(row[7]),
                        comment=row[8],
                    )
                    for row in await cur.fetchall()
                }

    async def delete(self, thread_id: int) -> None:
        pool = await self._get_pool()
        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute("DELETE FROM wp_events WHERE thread_id = %s", (thread_id,))
                await cur.execute("DELETE FROM reservations WHERE thread_id = %s", (thread_id,))

    async def save_event(self, thread_id: int, site_key: str, event_id: int) -> None:
        """Record that `thread_id` has a WordPress event on `site_key`. Called once per
        site that successfully created an event; sites that fail simply have no row here."""
        pool = await self._get_pool()
        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO wp_events (thread_id, site_key, event_id)
                    VALUES (%s, %s, %s) AS new
                    ON DUPLICATE KEY UPDATE event_id = new.event_id
                    """,
                    (thread_id, site_key, event_id),
                )

    async def get_events(self, thread_id: int) -> dict[str, int]:
        """Return {site_key: event_id} for every WordPress site an event was created on."""
        pool = await self._get_pool()
        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute("SELECT site_key, event_id FROM wp_events WHERE thread_id = %s", (thread_id,))
                rows = await cur.fetchall()
                return {row[0]: row[1] for row in rows}
