import logging
from dataclasses import dataclass

import aiomysql

logging.basicConfig(level=logging.INFO)


@dataclass
class Reservation:
    event_id: int | None
    author_id: int
    author_name: str
    event_title: str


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

    async def connect(self) -> None:
        """Create the connection pool and ensure the schema exists. Safe to call more than once."""
        if self._pool is not None:
            return
        self._pool = await aiomysql.create_pool(
            host=self._host,
            port=self._port,
            user=self._user,
            password=self._password,
            db=self._database,
            autocommit=True,
        )
        await self._ensure_schema()

    async def close(self) -> None:
        if self._pool is None:
            return
        self._pool.close()
        await self._pool.wait_closed()
        self._pool = None

    async def _ensure_schema(self) -> None:
        pool = self._require_pool()
        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS reservations (
                        thread_id BIGINT UNSIGNED NOT NULL PRIMARY KEY,
                        event_id BIGINT UNSIGNED NULL,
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
                for column in ("author_name", "event_title"):
                    if column not in existing_columns:
                        await cur.execute(
                            f"ALTER TABLE reservations ADD COLUMN {column} VARCHAR(255) NOT NULL DEFAULT ''"
                        )

                # Migration for tables created before event_id was allowed to be NULL
                # (a NULL event_id means the WordPress sync failed when the reservation was created).
                await cur.execute(
                    """
                    SELECT IS_NULLABLE FROM information_schema.columns
                    WHERE table_schema = %s AND table_name = 'reservations' AND column_name = 'event_id'
                    """,
                    (self._database,),
                )
                row = await cur.fetchone()
                if row is not None and row[0] == "NO":
                    await cur.execute("ALTER TABLE reservations MODIFY COLUMN event_id BIGINT UNSIGNED NULL")

    def _require_pool(self) -> aiomysql.Pool:
        if self._pool is None:
            raise RuntimeError("ReservationStore.connect() must be awaited before use.")
        return self._pool

    async def save(
        self, thread_id: int, event_id: int | None, author_id: int, author_name: str, event_title: str
    ) -> None:
        pool = self._require_pool()
        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO reservations (thread_id, event_id, author_id, author_name, event_title)
                    VALUES (%s, %s, %s, %s, %s) AS new
                    ON DUPLICATE KEY UPDATE
                        event_id = new.event_id,
                        author_id = new.author_id,
                        author_name = new.author_name,
                        event_title = new.event_title
                    """,
                    (thread_id, event_id, author_id, author_name, event_title),
                )

    async def get(self, thread_id: int) -> Reservation | None:
        pool = self._require_pool()
        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    "SELECT event_id, author_id, author_name, event_title FROM reservations WHERE thread_id = %s",
                    (thread_id,),
                )
                row = await cur.fetchone()
                if row is None:
                    return None
                return Reservation(event_id=row[0], author_id=row[1], author_name=row[2], event_title=row[3])

    async def delete(self, thread_id: int) -> None:
        pool = self._require_pool()
        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute("DELETE FROM reservations WHERE thread_id = %s", (thread_id,))
