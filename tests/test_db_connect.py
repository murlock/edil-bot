"""Connection-lifecycle tests for ReservationStore that need no MySQL server."""

import asyncio
from collections.abc import Iterator
from unittest.mock import AsyncMock, MagicMock, patch

import aiomysql
import pytest

from bot.db import ReservationStore


def make_store() -> ReservationStore:
    return ReservationStore(host="db.invalid", port=3306, user="u", password="p", database="d")


def make_pool() -> MagicMock:
    pool = MagicMock()
    pool.wait_closed = AsyncMock()
    return pool


@pytest.fixture(name="ensure_schema")
def ensure_schema_fixture() -> Iterator[AsyncMock]:
    with patch.object(ReservationStore, "_ensure_schema", new_callable=AsyncMock) as ensure_schema:
        yield ensure_schema


@pytest.mark.asyncio
@pytest.mark.usefixtures("ensure_schema")
async def test_failed_connect_is_retried_on_next_call() -> None:
    pool = make_pool()
    create_pool = AsyncMock(side_effect=[aiomysql.OperationalError(2003, "refused"), pool])
    store = make_store()

    with patch("bot.db.aiomysql.create_pool", create_pool):
        with pytest.raises(aiomysql.OperationalError):
            await store.connect()
        await store.connect()
        await store.connect()

    # One failed attempt, one success, then the cached pool is reused.
    assert create_pool.await_count == 2


@pytest.mark.asyncio
async def test_schema_failure_closes_pool_and_retries(ensure_schema: AsyncMock) -> None:
    first_pool, second_pool = make_pool(), make_pool()
    create_pool = AsyncMock(side_effect=[first_pool, second_pool])
    ensure_schema.side_effect = [aiomysql.OperationalError(1205, "lock wait timeout"), None]
    store = make_store()

    with patch("bot.db.aiomysql.create_pool", create_pool):
        with pytest.raises(aiomysql.OperationalError):
            await store.connect()
        first_pool.close.assert_called_once()
        first_pool.wait_closed.assert_awaited_once()

        await store.connect()

    assert create_pool.await_count == 2
    ensure_schema.assert_awaited_with(second_pool)
    second_pool.close.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.usefixtures("ensure_schema")
async def test_concurrent_first_use_creates_a_single_pool() -> None:
    async def slow_create_pool(**_: object) -> MagicMock:
        await asyncio.sleep(0)
        return make_pool()

    create_pool = AsyncMock(side_effect=slow_create_pool)
    store = make_store()

    with patch("bot.db.aiomysql.create_pool", create_pool):
        await asyncio.gather(store.connect(), store.connect(), store.connect())

    assert create_pool.await_count == 1
