import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

import aiosqlite

logger = logging.getLogger(__name__)


@dataclass
class Reservation:
    """Represents a reservation in the database."""

    thread_id: int
    event_id: int
    author_id: int
    author_name: str
    title: str
    created_at: datetime | None = None

    @classmethod
    def from_row(cls, row: aiosqlite.Row) -> "Reservation":
        """Create a Reservation from a database row."""
        return cls(
            thread_id=row["thread_id"],
            event_id=row["event_id"],
            author_id=row["author_id"],
            author_name=row["author_name"],
            title=row["title"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )


class ReservationRepository:
    """Repository for managing reservations in SQLite database."""

    def __init__(self, db_path: str = "reservations.db") -> None:
        """Initialize the repository with a database path."""
        self.db_path = db_path
        self._initialized = False

    async def initialize(self) -> None:
        """Initialize the database and create tables if they don't exist."""
        if self._initialized:
            return

        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS reservations (
                    thread_id INTEGER PRIMARY KEY,
                    event_id INTEGER NOT NULL,
                    author_id INTEGER NOT NULL,
                    author_name TEXT NOT NULL,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            await db.commit()
            logger.info("Database initialized successfully")

        self._initialized = True

    async def create(self, reservation: Reservation) -> None:
        """Create a new reservation."""
        if not self._initialized:
            await self.initialize()

        created_at = (
            reservation.created_at.isoformat()
            if reservation.created_at
            else datetime.now().isoformat()
        )
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    INSERT INTO reservations (thread_id, event_id, author_id, author_name, title, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        reservation.thread_id,
                        reservation.event_id,
                        reservation.author_id,
                        reservation.author_name,
                        reservation.title,
                        created_at,
                    ),
                )
                await db.commit()
                logger.info(
                    "Reservation created: thread_id=%d, event_id=%d",
                    reservation.thread_id,
                    reservation.event_id,
                )
        except aiosqlite.IntegrityError as e:
            logger.error(
                "Database integrity error creating reservation: thread_id=%d, error=%s",
                reservation.thread_id,
                e,
            )
            raise
        except aiosqlite.Error as e:
            logger.error(
                "Database error creating reservation: thread_id=%d, error=%s",
                reservation.thread_id,
                e,
            )
            raise

    async def get_by_thread_id(self, thread_id: int) -> Optional[Reservation]:
        """Get a reservation by thread ID."""
        if not self._initialized:
            await self.initialize()

        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM reservations WHERE thread_id = ?", (thread_id,)
            ) as cursor:
                row = await cursor.fetchone()
                if row is None:
                    return None
                return Reservation.from_row(row)

    async def get_by_event_id(self, event_id: int) -> Optional[Reservation]:
        """Get a reservation by WordPress event ID."""
        if not self._initialized:
            await self.initialize()

        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM reservations WHERE event_id = ?", (event_id,)
            ) as cursor:
                row = await cursor.fetchone()
                if row is None:
                    return None
                return Reservation.from_row(row)

    async def delete_by_thread_id(self, thread_id: int) -> bool:
        """Delete a reservation by thread ID. Returns True if deleted, False if not found."""
        if not self._initialized:
            await self.initialize()

        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("DELETE FROM reservations WHERE thread_id = ?", (thread_id,))
            await db.commit()
            deleted = cursor.rowcount > 0
            if deleted:
                logger.info("Reservation deleted: thread_id=%d", thread_id)
            return deleted

    async def get_all(self) -> list[Reservation]:
        """Get all reservations."""
        if not self._initialized:
            await self.initialize()

        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM reservations ORDER BY created_at DESC") as cursor:
                rows = await cursor.fetchall()
                return [Reservation.from_row(row) for row in rows]

    async def get_by_author_id(self, author_id: int) -> list[Reservation]:
        """Get all reservations by a specific author."""
        if not self._initialized:
            await self.initialize()

        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM reservations WHERE author_id = ? ORDER BY created_at DESC",
                (author_id,),
            ) as cursor:
                rows = await cursor.fetchall()
                return [Reservation.from_row(row) for row in rows]

    async def exists(self, thread_id: int) -> bool:
        """Check if a reservation exists for the given thread ID."""
        reservation = await self.get_by_thread_id(thread_id)
        return reservation is not None
