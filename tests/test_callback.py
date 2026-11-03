import datetime
from collections.abc import Iterator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.main import ReservationModal
from bot.wordpress import BotException, CreateResult, EventCalendar
from tests.factories import make_reservation_modal


@pytest.fixture(name="interaction")
def interaction_fixture() -> MagicMock:
    interaction = MagicMock()
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


@pytest.fixture(name="thread")
def thread_fixture() -> MagicMock:
    thread = MagicMock()
    thread.id = 42
    thread.jump_url = "https://discord.test/channels/1/42"
    thread.add_user = AsyncMock()
    thread.send = AsyncMock()
    return thread


@pytest.fixture(name="forum")
def forum_fixture(thread: MagicMock) -> Iterator[MagicMock]:
    forum = MagicMock()
    forum.permissions_for.return_value.create_public_threads = True
    forum.create_thread = AsyncMock(return_value=thread)
    with patch("bot.main.get_channel", return_value=forum):
        yield forum


@pytest.fixture(name="wordpress")
def wordpress_fixture() -> Iterator[MagicMock]:
    with patch("bot.main.wordpress") as wp:
        wp.site_keys = ["site1", "site2"]
        wp.delete_calendar_event = AsyncMock()
        yield wp


@pytest.fixture(name="reservations")
def reservations_fixture() -> Iterator[MagicMock]:
    with patch("bot.main.reservations") as db:
        db.ping = AsyncMock()
        db.save = AsyncMock()
        db.save_event = AsyncMock()
        yield db


def make_modal() -> ReservationModal:
    target = datetime.date.today() + datetime.timedelta(days=5)
    return make_reservation_modal(date=target.isoformat())


@pytest.mark.asyncio
@pytest.mark.usefixtures("forum")
async def test_callback_partial_wordpress_failure_is_reported_and_saved(
    interaction: MagicMock,
    thread: MagicMock,
    wordpress: MagicMock,
    reservations: MagicMock,
) -> None:
    wordpress.create_calendar_event = AsyncMock(
        return_value=CreateResult(
            events={"site1": EventCalendar(id=1, url="https://site1.example/1")},
            failures={"site2": BotException("boom")},
        )
    )

    await make_modal().callback(interaction)

    thread.send.assert_awaited_once()
    assert "site2" in thread.send.await_args.args[0]
    assert "pour : site2" in interaction.followup.send.await_args_list[-1].args[0]
    reservations.save_event.assert_awaited_once_with(thread_id=42, site_key="site1", event_id=1)
    wordpress.delete_calendar_event.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.usefixtures("forum")
async def test_callback_db_failure_rolls_back_wordpress_events(
    interaction: MagicMock,
    thread: MagicMock,
    wordpress: MagicMock,
    reservations: MagicMock,
) -> None:
    wordpress.create_calendar_event = AsyncMock(
        return_value=CreateResult(
            events={"site1": EventCalendar(id=1, url="https://site1.example/1")},
            failures={},
        )
    )
    reservations.save.side_effect = RuntimeError("db down")
    wordpress.delete_calendar_event.return_value = MagicMock(failures={})

    await make_modal().callback(interaction)

    wordpress.delete_calendar_event.assert_awaited_once_with({"site1": 1})
    assert "enregistrement" in thread.send.await_args.args[0]
    assert "n'a pas pu être enregistrée" in interaction.followup.send.await_args_list[-1].args[0]


@pytest.mark.asyncio
async def test_callback_db_unavailable_publishes_nothing(
    interaction: MagicMock,
    forum: MagicMock,
    wordpress: MagicMock,
    reservations: MagicMock,
) -> None:
    reservations.ping.side_effect = RuntimeError("db down")
    wordpress.create_calendar_event = AsyncMock()

    await make_modal().callback(interaction)

    forum.create_thread.assert_not_awaited()
    wordpress.create_calendar_event.assert_not_awaited()
    reservations.save.assert_not_awaited()
    interaction.followup.send.assert_awaited_once()
    assert "temporairement indisponible" in interaction.followup.send.await_args.args[0]
