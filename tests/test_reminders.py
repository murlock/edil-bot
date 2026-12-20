import datetime
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from bot import main, reminders
from bot.db import Reservation
from tests.factories import make_reservation

FORUM_ID = 500
THREAD_ID = 42
NOW = datetime.datetime(2026, 12, 13, 13, 0, tzinfo=reminders.TIMEZONE)
TODAY = NOW.date()


def _make_thread(
    *,
    thread_id: int = THREAD_ID,
    parent_id: int = FORUM_ID,
    locked: bool = False,
    archived: bool = False,
) -> MagicMock:
    thread = MagicMock(spec=discord.Thread)
    thread.id = thread_id
    thread.parent_id = parent_id
    thread.locked = locked
    thread.archived = archived
    thread.last_message_id = discord.utils.time_snowflake(NOW - datetime.timedelta(days=30))
    thread.send = AsyncMock()
    return thread


def _make_client(*channels: MagicMock | Exception) -> MagicMock:
    """A client whose successive fetch_channel calls return (or raise) the given values."""
    client = MagicMock(spec=discord.Client)
    client.fetch_channel = AsyncMock(side_effect=list(channels))
    return client


def _make_store(found: dict[int, Reservation]) -> MagicMock:
    """A store whose list_between filters `found` by date, like the real query."""

    async def list_between(start: datetime.date, end: datetime.date) -> dict[int, Reservation]:
        return {
            thread_id: reservation
            for thread_id, reservation in found.items()
            if reservation.event_date is not None and start <= reservation.event_date <= end
        }

    store = MagicMock()
    store.list_between = AsyncMock(side_effect=list_between)
    return store


def _upcoming(**overrides: object) -> Reservation:
    return make_reservation(1, **{"event_date": TODAY + datetime.timedelta(days=7), **overrides})


async def _run(thread: MagicMock, reservation: Reservation | None = None) -> None:
    store = _make_store({thread.id: reservation or _upcoming()})
    await reminders.wake_up_upcoming_threads(_make_client(thread), store, FORUM_ID, NOW)


async def test_posts_event_details_in_thread() -> None:
    thread = _make_thread()
    await _run(thread, _upcoming(event_title="Soirée Catan", end_time=datetime.time(12, 30)))
    thread.send.assert_awaited_once()
    assert thread.send.await_args.args[0] == (
        "👋 L'ouverture « Soirée Catan » approche : dimanche 20 décembre, 10h - 12h30. Qui vient ?"
    )


async def test_reminder_never_mentions_anyone() -> None:
    thread = _make_thread()
    await _run(thread, _upcoming(event_title="@everyone"))
    assert thread.send.await_args.kwargs["allowed_mentions"].to_dict() == {"parse": []}


async def test_reads_only_events_seven_days_and_one_day_ahead() -> None:
    store = _make_store({})
    await reminders.wake_up_upcoming_threads(_make_client(), store, FORUM_ID, NOW)
    week, tomorrow = datetime.date(2026, 12, 20), datetime.date(2026, 12, 14)
    assert [call.args for call in store.list_between.await_args_list] == [(week, week), (tomorrow, tomorrow)]


async def test_archived_thread_is_woken_up() -> None:
    thread = _make_thread(archived=True)
    await _run(thread)
    thread.send.assert_awaited_once()


async def test_recently_active_thread_is_woken_up_too() -> None:
    thread = _make_thread()
    thread.last_message_id = discord.utils.time_snowflake(NOW - datetime.timedelta(minutes=1))
    await _run(thread)
    thread.send.assert_awaited_once()


async def test_locked_thread_is_skipped() -> None:
    thread = _make_thread(locked=True)
    await _run(thread)
    thread.send.assert_not_awaited()


async def test_thread_of_another_channel_is_skipped() -> None:
    thread = _make_thread(parent_id=FORUM_ID + 1)
    await _run(thread)
    thread.send.assert_not_awaited()


@pytest.mark.parametrize("status", [404, 403, 500])
async def test_unreachable_thread_does_not_block_the_next_one(status: int) -> None:
    response = MagicMock(status=status, reason="error")
    error = discord.NotFound if status == 404 else discord.HTTPException
    thread = _make_thread(thread_id=43)
    store = _make_store({THREAD_ID: _upcoming(), 43: _upcoming()})
    await reminders.wake_up_upcoming_threads(
        _make_client(error(response, "error"), thread), store, FORUM_ID, NOW
    )
    thread.send.assert_awaited_once()


async def test_failed_post_does_not_block_the_next_one() -> None:
    broken = _make_thread()
    broken.send.side_effect = discord.HTTPException(MagicMock(status=500, reason="error"), "error")
    thread = _make_thread(thread_id=43)
    store = _make_store({THREAD_ID: _upcoming(), 43: _upcoming()})
    await reminders.wake_up_upcoming_threads(_make_client(broken, thread), store, FORUM_ID, NOW)
    thread.send.assert_awaited_once()


def test_job_is_scheduled_at_13h_paris_time() -> None:
    assert main.wake_up_threads.time == [datetime.time(13, tzinfo=reminders.TIMEZONE)]
    assert reminders.TIMEZONE.key == "Europe/Paris"


async def test_database_failure_does_not_stop_the_daily_job(monkeypatch: pytest.MonkeyPatch) -> None:
    store = MagicMock()
    store.list_between = AsyncMock(side_effect=ConnectionError("database down"))
    monkeypatch.setattr(main, "reservations", store)
    await main.wake_up_threads()
    store.list_between.assert_awaited_once()


async def test_on_ready_starts_the_job_only_once(monkeypatch: pytest.MonkeyPatch) -> None:
    client = MagicMock(spec=discord.Bot)
    monkeypatch.setattr(main, "bot", client)
    store = MagicMock()
    store.connect = AsyncMock()
    monkeypatch.setattr(main, "reservations", store)
    try:
        await main.on_ready()
        assert main.wake_up_threads.is_running()
        await main.on_ready()  # Discord fires it again on reconnect; starting twice would raise.
        assert main.wake_up_threads.is_running()
    finally:
        main.wake_up_threads.cancel()


def _tomorrow(**overrides: object) -> Reservation:
    return _upcoming(**{"event_date": TODAY + datetime.timedelta(days=1), **overrides})


async def test_event_of_tomorrow_gets_its_own_reminder() -> None:
    thread = _make_thread()
    await _run(thread, _tomorrow(event_title="Soirée Catan"))
    thread.send.assert_awaited_once()
    assert thread.send.await_args.args[0] == (
        "👋 C'est demain ! L'ouverture « Soirée Catan » a lieu lundi 14 décembre, 10h - 12h. Qui vient ?"
    )


async def test_reminder_of_tomorrow_never_mentions_anyone() -> None:
    thread = _make_thread()
    await _run(thread, _tomorrow(event_title="@everyone"))
    assert thread.send.await_args.kwargs["allowed_mentions"].to_dict() == {"parse": []}


async def test_both_reminders_are_sent_in_the_same_run() -> None:
    week_thread = _make_thread()
    tomorrow_thread = _make_thread(thread_id=43)
    store = _make_store({THREAD_ID: _upcoming(), 43: _tomorrow()})
    await reminders.wake_up_upcoming_threads(_make_client(week_thread, tomorrow_thread), store, FORUM_ID, NOW)
    assert "approche" in week_thread.send.await_args.args[0]
    assert "C'est demain" in tomorrow_thread.send.await_args.args[0]


@pytest.mark.parametrize("thread_kwargs", [{"locked": True}, {"parent_id": FORUM_ID + 1}])
async def test_reminder_of_tomorrow_skips_locked_or_foreign_threads(thread_kwargs: dict[str, int]) -> None:
    thread = _make_thread(**thread_kwargs)  # type: ignore[arg-type]  # mypy cannot match the kwargs dict
    await _run(thread, _tomorrow())
    thread.send.assert_not_awaited()
