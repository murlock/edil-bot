import datetime
import random
from collections.abc import AsyncIterator

import aiomysql
import pytest
import pytest_asyncio

from bot.db import Reservation, ReservationStore
from tests.factories import make_reservation
from tests.mysql_settings import MySQLSettings


def _make_store(settings: MySQLSettings) -> ReservationStore:
    return ReservationStore(
        host=settings.host,
        port=settings.port,
        user=settings.user,
        password=settings.password,
        database=settings.database,
    )


SAMPLE_DATE = datetime.date(2030, 1, 1)
SAMPLE_START = datetime.time(10, 0)
SAMPLE_END = datetime.time(12, 0)
SAMPLE_TYPE = "Jeu Libre"


def _random_thread_id() -> int:
    # A fresh random ID per test avoids collisions with other tests / leftover rows,
    # without needing to truncate the shared table between tests.
    return random.randint(10**15, 2**63 - 1)


@pytest_asyncio.fixture(name="store")
async def store_fixture(mysql_settings: MySQLSettings) -> AsyncIterator[ReservationStore]:
    reservation_store = _make_store(mysql_settings)
    await reservation_store.connect()
    yield reservation_store
    await reservation_store.close()


@pytest.mark.asyncio
async def test_get_missing_reservation_returns_none(store: ReservationStore) -> None:
    assert await store.get(_random_thread_id()) is None


@pytest.mark.asyncio
async def test_save_and_get_roundtrip(store: ReservationStore) -> None:
    thread_id = _random_thread_id()
    await store.save(
        thread_id,
        Reservation(
            author_id=123456,
            author_name="Alice",
            event_title="Anniversaire",
            event_type=SAMPLE_TYPE,
            event_date=SAMPLE_DATE,
            start_time=SAMPLE_START,
            end_time=SAMPLE_END,
            comment="Un commentaire",
        ),
    )
    try:
        assert await store.get(thread_id) == Reservation(
            author_id=123456,
            author_name="Alice",
            event_title="Anniversaire",
            event_type=SAMPLE_TYPE,
            event_date=SAMPLE_DATE,
            start_time=SAMPLE_START,
            end_time=SAMPLE_END,
            comment="Un commentaire",
        )
    finally:
        await store.delete(thread_id)


@pytest.mark.asyncio
async def test_get_events_empty_when_wordpress_sync_failed(store: ReservationStore) -> None:
    """A reservation can exist without any wp_events row when WordPress sync failed at
    creation time; the reservation must still be persisted and retrievable so
    `/annulation` keeps working."""
    thread_id = _random_thread_id()
    await store.save(
        thread_id,
        Reservation(
            author_id=123456,
            author_name="Alice",
            event_title="Anniversaire",
            event_type=SAMPLE_TYPE,
            event_date=SAMPLE_DATE,
            start_time=SAMPLE_START,
            end_time=SAMPLE_END,
            comment="",
        ),
    )
    try:
        assert await store.get(thread_id) == Reservation(
            author_id=123456,
            author_name="Alice",
            event_title="Anniversaire",
            event_type=SAMPLE_TYPE,
            event_date=SAMPLE_DATE,
            start_time=SAMPLE_START,
            end_time=SAMPLE_END,
            comment="",
        )
        assert await store.get_events(thread_id) == {}
    finally:
        await store.delete(thread_id)


@pytest.mark.asyncio
async def test_save_upserts_existing_thread(store: ReservationStore) -> None:
    thread_id = _random_thread_id()
    await store.save(
        thread_id,
        Reservation(
            author_id=2,
            author_name="Bob",
            event_title="Reunion",
            event_type=SAMPLE_TYPE,
            event_date=SAMPLE_DATE,
            start_time=SAMPLE_START,
            end_time=SAMPLE_END,
            comment="",
        ),
    )
    try:
        await store.save(
            thread_id,
            Reservation(
                author_id=2,
                author_name="Bob",
                event_title="Reunion (updated)",
                event_type=SAMPLE_TYPE,
                event_date=SAMPLE_DATE,
                start_time=SAMPLE_START,
                end_time=SAMPLE_END,
                comment="",
            ),
        )
        reservation = await store.get(thread_id)
        assert reservation is not None
        assert reservation.event_title == "Reunion (updated)"
    finally:
        await store.delete(thread_id)


@pytest.mark.asyncio
async def test_save_and_get_events_roundtrip(store: ReservationStore) -> None:
    thread_id = _random_thread_id()
    await store.save(
        thread_id,
        Reservation(
            author_id=2,
            author_name="Bob",
            event_title="Reunion",
            event_type=SAMPLE_TYPE,
            event_date=SAMPLE_DATE,
            start_time=SAMPLE_START,
            end_time=SAMPLE_END,
            comment="",
        ),
    )
    try:
        await store.save_event(thread_id=thread_id, site_key="site1", event_id=42)
        await store.save_event(thread_id=thread_id, site_key="site2", event_id=99)
        assert await store.get_events(thread_id) == {"site1": 42, "site2": 99}
    finally:
        await store.delete(thread_id)


@pytest.mark.asyncio
async def test_save_event_upserts_existing_site(store: ReservationStore) -> None:
    thread_id = _random_thread_id()
    await store.save(
        thread_id,
        Reservation(
            author_id=2,
            author_name="Bob",
            event_title="Reunion",
            event_type=SAMPLE_TYPE,
            event_date=SAMPLE_DATE,
            start_time=SAMPLE_START,
            end_time=SAMPLE_END,
            comment="",
        ),
    )
    try:
        await store.save_event(thread_id=thread_id, site_key="site1", event_id=1)
        await store.save_event(thread_id=thread_id, site_key="site1", event_id=2)
        assert await store.get_events(thread_id) == {"site1": 2}
    finally:
        await store.delete(thread_id)


@pytest.mark.asyncio
async def test_delete_removes_reservation_and_events(store: ReservationStore) -> None:
    thread_id = _random_thread_id()
    await store.save(
        thread_id,
        Reservation(
            author_id=2,
            author_name="Carl",
            event_title="Test",
            event_type=SAMPLE_TYPE,
            event_date=SAMPLE_DATE,
            start_time=SAMPLE_START,
            end_time=SAMPLE_END,
            comment="",
        ),
    )
    await store.save_event(thread_id=thread_id, site_key="site1", event_id=1)
    await store.delete(thread_id)
    assert await store.get(thread_id) is None
    assert await store.get_events(thread_id) == {}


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
    await store.save(
        thread_id,
        Reservation(
            author_id=2,
            author_name="Dana",
            event_title="Test",
            event_type=SAMPLE_TYPE,
            event_date=SAMPLE_DATE,
            start_time=SAMPLE_START,
            end_time=SAMPLE_END,
            comment="",
        ),
    )
    try:
        assert await store.get(thread_id) is not None
    finally:
        await store.delete(thread_id)


@pytest.mark.asyncio
async def test_use_before_connect_connects_lazily(mysql_settings: MySQLSettings) -> None:
    reservation_store = _make_store(mysql_settings)
    try:
        await reservation_store.ping()
        assert await reservation_store.get(_random_thread_id()) is None
    finally:
        await reservation_store.close()


@pytest.mark.asyncio
async def test_migration_backfills_columns_on_older_table(mysql_settings: MySQLSettings) -> None:
    """A `reservations` table created before author_name/event_title existed should get
    those columns added transparently the next time the bot connects, instead of erroring."""
    conn = await aiomysql.connect(
        host=mysql_settings.host,
        port=mysql_settings.port,
        user=mysql_settings.user,
        password=mysql_settings.password,
        db=mysql_settings.database,
        autocommit=True,
    )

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

    migrated_store = _make_store(mysql_settings)
    await migrated_store.connect()
    try:
        reservation = await migrated_store.get(thread_id)
        assert reservation is not None
        assert reservation.author_id == 2
        assert reservation.author_name == ""
        assert reservation.event_title == ""
        assert reservation.event_type == ""
        assert reservation.event_date is None
        assert reservation.start_time is None
        assert reservation.end_time is None
        assert reservation.comment == ""

        # The pre-multi-site event_id column must have been backfilled into wp_events
        # under site_key='site1' and dropped from reservations.
        assert await migrated_store.get_events(thread_id) == {"site1": 1}

        # A reservation can be saved with no WordPress event at all (sync failure).
        other_thread_id = _random_thread_id()
        await migrated_store.save(
            other_thread_id,
            Reservation(
                author_id=3,
                author_name="Eve",
                event_title="Test",
                event_type=SAMPLE_TYPE,
                event_date=SAMPLE_DATE,
                start_time=SAMPLE_START,
                end_time=SAMPLE_END,
                comment="",
            ),
        )
        other_reservation = await migrated_store.get(other_thread_id)
        assert other_reservation is not None
        assert await migrated_store.get_events(other_thread_id) == {}
        await migrated_store.delete(other_thread_id)
    finally:
        await migrated_store.delete(thread_id)
        await migrated_store.close()


@pytest.mark.asyncio
async def test_list_between_includes_both_bounds_and_nothing_else(store: ReservationStore) -> None:
    first, last = datetime.date(2031, 3, 1), datetime.date(2031, 3, 8)
    dates = [first - datetime.timedelta(days=1), first, last, last + datetime.timedelta(days=1), None]
    saved = {_random_thread_id(): make_reservation(1, event_date=date) for date in dates}
    try:
        for thread_id, reservation in saved.items():
            await store.save(thread_id, reservation)
        expected = {
            thread_id: reservation
            for thread_id, reservation in saved.items()
            if reservation.event_date in (first, last)
        }
        assert await store.list_between(first, last) == expected
    finally:
        for thread_id in saved:
            await store.delete(thread_id)
