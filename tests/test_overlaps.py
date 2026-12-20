import datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from bot.db import Reservation
from bot.overlaps import DISCORD_MESSAGE_LIMIT, find_overlaps, format_overlap_message
from tests.factories import make_reservation

DAY = datetime.date(2031, 2, 13)
GUILD_ID = 7


def make_store(*reservations: Reservation) -> MagicMock:
    """A store whose thread ids are 1, 2, 3... in the given order."""
    store = MagicMock()
    store.list_between = AsyncMock(return_value=dict(enumerate(reservations, start=1)))
    return store


def make_event(start: int, end: int, **overrides: object) -> Reservation:
    times = {"start_time": datetime.time(start), "end_time": datetime.time(end)}
    return make_reservation(111, **{"event_date": DAY, **times, **overrides})


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        ("14:00", "18:00", True),  # identical
        ("12:00", "15:00", True),  # runs into the beginning
        ("17:00", "20:00", True),  # starts before the end
        ("15:00", "16:00", True),  # inside
        ("10:00", "22:00", True),  # around
        ("18:00", "20:00", True),  # starts when the existing event ends
        ("18:30", "20:00", True),  # starts half an hour after
        ("19:00", "20:00", True),  # starts one hour after
        ("19:01", "20:00", False),  # starts more than one hour after
        ("10:00", "14:00", True),  # ends when the existing event starts
        ("10:00", "13:00", True),  # ends one hour before
        ("10:00", "12:59", False),  # ends more than one hour before
    ],
)
async def test_find_overlaps_includes_events_less_than_one_hour_apart(
    start: str, end: str, expected: bool
) -> None:
    store = make_store(make_event(14, 18))

    overlaps = await find_overlaps(
        store, DAY, datetime.time.fromisoformat(start), datetime.time.fromisoformat(end)
    )

    assert bool(overlaps) is expected
    store.list_between.assert_awaited_once_with(DAY, DAY)


async def test_find_overlaps_returns_every_match_whatever_its_type() -> None:
    store = make_store(
        make_event(14, 16, event_type="Tournoi"), make_event(8, 12), make_event(15, 18, event_type="Jeu Libre")
    )

    overlaps = await find_overlaps(store, DAY, datetime.time(14), datetime.time(18))

    assert list(overlaps) == [1, 3]


async def test_find_overlaps_ignores_the_excluded_thread() -> None:
    store = make_store(make_event(14, 18))

    assert not await find_overlaps(store, DAY, datetime.time(14), datetime.time(18), exclude_thread_id=1)


async def test_find_overlaps_ignores_old_reservations_without_times() -> None:
    store = make_store(make_event(14, 18, start_time=None, end_time=None))

    assert not await find_overlaps(store, DAY, datetime.time(14), datetime.time(18))


def test_message_gives_details_author_and_thread_link() -> None:
    event = make_event(14, 18, event_title="Soirée jeux", comment="4 tables")

    message = format_overlap_message({42: event}, GUILD_ID)

    assert "[Jeu Libre] Soirée jeux" in message
    assert "Jeudi 13 février" in message
    assert "14h - 18h" in message
    assert "<@111>" in message
    assert "4 tables" in message
    assert "https://discord.com/channels/7/42" in message


def test_message_mentions_the_one_hour_margin() -> None:
    assert "moins d'une heure" in format_overlap_message({42: make_event(14, 18)}, GUILD_ID)


def test_message_omits_an_empty_comment() -> None:
    assert "Commentaire" not in format_overlap_message({42: make_event(14, 18)}, GUILD_ID)


def test_message_fits_in_discord_limit() -> None:
    event = make_event(14, 18, event_title="t" * 255, comment="c" * 4000)

    message = format_overlap_message({thread_id: event for thread_id in range(1, 21)}, GUILD_ID)

    assert len(message) <= DISCORD_MESSAGE_LIMIT
    assert "https://discord.com/channels/7/1)" in message
    assert "autre(s) évènement(s)" in message
