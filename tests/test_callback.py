import datetime
from collections.abc import Iterator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.forms import OverlapView
from bot.main import ReservationModal
from bot.wordpress import BotException, CreateResult, EventCalendar
from tests.factories import make_interaction, make_reservation, make_reservation_modal


@pytest.fixture(name="interaction")
def interaction_fixture() -> MagicMock:
    return make_interaction()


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
        db.list_between = AsyncMock(return_value={})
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


async def submit_overlapping(interaction: MagicMock, reservations: MagicMock) -> OverlapView:
    """Submit a 10h-12h event on a day that already has one (thread 99), and return the buttons shown."""
    reservations.list_between.return_value = {99: make_reservation(111)}
    await make_modal().callback(interaction)
    view = interaction.followup.send.await_args.kwargs["view"]
    assert isinstance(view, OverlapView)
    return view


async def test_callback_overlap_publishes_nothing_and_links_the_existing_thread(
    interaction: MagicMock, forum: MagicMock, wordpress: MagicMock, reservations: MagicMock
) -> None:
    wordpress.create_calendar_event = AsyncMock()

    view = await submit_overlapping(interaction, reservations)

    forum.create_thread.assert_not_awaited()
    wordpress.create_calendar_event.assert_not_awaited()
    reservations.save.assert_not_awaited()
    assert view.force_button.label == "Créer quand même"
    interaction.followup.send.assert_awaited_once()
    assert "https://discord.com/channels/1/99" in interaction.followup.send.await_args.args[0]
    assert interaction.followup.send.await_args.kwargs["ephemeral"] is True


async def test_force_button_creates_the_event_despite_the_overlap(
    interaction: MagicMock, forum: MagicMock, wordpress: MagicMock, reservations: MagicMock
) -> None:
    wordpress.create_calendar_event = AsyncMock(return_value=CreateResult(events={}, failures={}))
    view = await submit_overlapping(interaction, reservations)

    await view.force_button.callback(interaction)

    interaction.response.edit_message.assert_awaited_once_with(view=None)
    assert view.is_finished()  # a second click must not create a second event
    forum.create_thread.assert_awaited_once()
    wordpress.create_calendar_event.assert_awaited_once()
    reservations.save.assert_awaited_once()


@pytest.mark.usefixtures("forum", "wordpress")
async def test_change_button_reopens_the_filled_form(interaction: MagicMock, reservations: MagicMock) -> None:
    view = await submit_overlapping(interaction, reservations)

    await view.change_button.callback(interaction)

    modal = interaction.response.send_modal.await_args.args[0]
    assert isinstance(modal, ReservationModal)
    assert modal.name.value == "Test Event"
    assert modal.start.value == "10:00"
    assert modal.event_type == "Jeu Libre"
    assert not view.is_finished()  # closing the form must leave the choice available
