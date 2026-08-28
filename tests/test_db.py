import os
import random

import aiomysql
import pytest
import pytest_asyncio

from bot.db import Reservation, ReservationStore


def _store_kwargs() -> dict:
    """Keyword args matching ReservationStore's constructor (uses `database`)."""
    return {
        "host": os.getenv("DB_TEST_HOST", "127.0.0.1"),
        "port": int(os.getenv("DB_TEST_PORT", "3306")),
        "user": os.getenv("DB_TEST_USER", "root"),
        "password": os.getenv("DB_TEST_PASSWORD", ""),
        "database": os.getenv("DB_TEST_NAME", "edil_bot_test"),
    }


def _raw_connect_kwargs() -> dict:
    """Keyword args matching aiomysql.connect()'s signature (uses `db`, not `database`)."""
    kwargs = _store_kwargs()
    kwargs["db"] = kwargs.pop("database")
    return kwargs


def _random_thread_id() -> int:
    # A fresh random ID per test avoids collisions with other tests / leftover rows,
    # without needing to truncate the shared table between tests.
    return random.randint(10**15, 2**63 - 1)


@pytest_asyncio.fixture
async def store():
    reservation_store = ReservationStore(**_store_kwargs())
    try:
        await reservation_store.connect()
    except (OSError, aiomysql.Error) as exc:
        pytest.skip(f"No MySQL server reachable for the integration tests ({exc}).")
    yield reservation_store
    await reservation_store.close()


@pytest.mark.asyncio
async def test_get_missing_reservation_returns_none(store: ReservationStore) -> None:
    assert await store.get(_random_thread_id()) is None


@pytest.mark.asyncio
async def test_save_and_get_roundtrip(store: ReservationStore) -> None:
    thread_id = _random_thread_id()
    await store.save(
        thread_id=thread_id,
        event_id=42,
        author_id=123456,
        author_name="Alice",
        event_title="Anniversaire",
    )
    try:
        assert await store.get(thread_id) == Reservation(
            event_id=42, author_id=123456, author_name="Alice", event_title="Anniversaire"
        )
    finally:
        await store.delete(thread_id)


@pytest.mark.asyncio
async def test_save_and_get_with_null_event_id(store: ReservationStore) -> None:
    """event_id is None when WordPress sync failed at reservation creation time; the
    reservation must still be persisted and retrievable so `/annulation` keeps working."""
    thread_id = _random_thread_id()
    await store.save(
        thread_id=thread_id,
        event_id=None,
        author_id=123456,
        author_name="Alice",
        event_title="Anniversaire",
    )
    try:
        assert await store.get(thread_id) == Reservation(
            event_id=None, author_id=123456, author_name="Alice", event_title="Anniversaire"
        )
    finally:
        await store.delete(thread_id)


@pytest.mark.asyncio
async def test_save_upserts_existing_thread(store: ReservationStore) -> None:
    thread_id = _random_thread_id()
    await store.save(thread_id=thread_id, event_id=1, author_id=2, author_name="Bob", event_title="Reunion")
    try:
        await store.save(
            thread_id=thread_id, event_id=99, author_id=2, author_name="Bob", event_title="Reunion (updated)"
        )
        reservation = await store.get(thread_id)
        assert reservation is not None
        assert reservation.event_id == 99
        assert reservation.event_title == "Reunion (updated)"
    finally:
        await store.delete(thread_id)


@pytest.mark.asyncio
async def test_delete_removes_reservation(store: ReservationStore) -> None:
    thread_id = _random_thread_id()
    await store.save(thread_id=thread_id, event_id=1, author_id=2, author_name="Carl", event_title="Test")
    await store.delete(thread_id)
    assert await store.get(thread_id) is None


@pytest.mark.asyncio
async def test_delete_missing_reservation_is_a_noop(store: ReservationStore) -> None:
    # Deleting a thread that was never saved (or already cancelled) must not raise.
    await store.delete(_random_thread_id())


@pytest.mark.asyncio
async def test_connect_is_idempotent(store: ReservationStore) -> None:
    # The bot calls connect() again on every on_ready (e.g. gateway reconnects); it must
    # not raise or lose the existing pool/schema.
    await store.connect()
    thread_id = _random_thread_id()
    await store.save(thread_id=thread_id, event_id=1, author_id=2, author_name="Dana", event_title="Test")
    try:
        assert await store.get(thread_id) is not None
    finally:
        await store.delete(thread_id)


@pytest.mark.asyncio
async def test_use_before_connect_raises() -> None:
    reservation_store = ReservationStore(**_store_kwargs())
    with pytest.raises(RuntimeError):
        await reservation_store.get(_random_thread_id())


@pytest.mark.asyncio
async def test_migration_backfills_columns_on_older_table() -> None:
    """A `reservations` table created before author_name/event_title existed should get
    those columns added transparently the next time the bot connects, instead of erroring."""
    try:
        # pylint: disable-next=unexpected-keyword-arg
        conn = await aiomysql.connect(**_raw_connect_kwargs(), autocommit=True)  # type: ignore[arg-type]
    except (OSError, aiomysql.Error) as exc:
        pytest.skip(f"No MySQL server reachable for the integration tests ({exc}).")

    thread_id = _random_thread_id()
    async with conn.cursor() as cur:
        # Recreate the table as it looked before this migration was introduced.
        await cur.execute("DROP TABLE IF EXISTS reservations")
        await cur.execute(
            """
            CREATE TABLE reservations (
                thread_id BIGINT UNSIGNED NOT NULL PRIMARY KEY,
                event_id BIGINT UNSIGNED NOT NULL,
                author_id BIGINT UNSIGNED NOT NULL,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        await cur.execute(
            "INSERT INTO reservations (thread_id, event_id, author_id) VALUES (%s, %s, %s)",
            (thread_id, 1, 2),
        )
    conn.close()

    migrated_store = ReservationStore(**_store_kwargs())
    await migrated_store.connect()
    try:
        reservation = await migrated_store.get(thread_id)
        assert reservation is not None
        assert reservation.event_id == 1
        assert reservation.author_id == 2
        assert reservation.author_name == ""
        assert reservation.event_title == ""

        # event_id must now accept NULL (WordPress sync failures are persisted, not dropped).
        other_thread_id = _random_thread_id()
        await migrated_store.save(
            thread_id=other_thread_id, event_id=None, author_id=3, author_name="Eve", event_title="Test"
        )
        other_reservation = await migrated_store.get(other_thread_id)
        assert other_reservation is not None
        assert other_reservation.event_id is None
        await migrated_store.delete(other_thread_id)
    finally:
        await migrated_store.delete(thread_id)
        await migrated_store.close()
