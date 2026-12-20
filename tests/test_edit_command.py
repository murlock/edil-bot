import datetime
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from bot import main
from bot.db import Reservation
from bot.forms import OverlapView
from bot.wordpress import EventCalendar, UpdateResult
from tests.factories import make_interaction, make_member, make_reservation

AUTHOR_ID = 111
OTHER_ID = 222


def _make_reservation(**overrides: object) -> Reservation:
    return make_reservation(AUTHOR_ID, **{"comment": "Ancien commentaire", **overrides})


def _make_thread() -> MagicMock:
    thread = MagicMock(spec=discord.Thread)
    thread.id = 42
    thread.jump_url = "https://discord.test/channels/1/42"
    thread.edit = AsyncMock()
    thread.send = AsyncMock()
    starter = MagicMock(spec=discord.Message)
    starter.edit = AsyncMock()
    thread.fetch_message = AsyncMock(return_value=starter)
    return thread


def _make_ctx(thread: discord.abc.Messageable, author_id: int = AUTHOR_ID) -> MagicMock:
    ctx = MagicMock(spec=discord.ApplicationContext)
    ctx.channel = thread
    ctx.author = make_member(author_id)
    ctx.response.send_message = AsyncMock()
    ctx.response.send_modal = AsyncMock()
    return ctx


def _sent_text(ctx: MagicMock) -> str:
    ctx.response.send_message.assert_awaited_once()
    return str(ctx.response.send_message.await_args.args[0])


@pytest.fixture(autouse=True)
def reservation_store(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    store = MagicMock()
    store.get = AsyncMock(return_value=_make_reservation())
    store.get_events = AsyncMock(return_value={})
    store.save = AsyncMock()
    store.list_between = AsyncMock(return_value={})
    monkeypatch.setattr(main, "reservations", store)
    return store


@pytest.fixture(autouse=True)
def wordpress(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    wp = MagicMock()
    wp.update_calendar_event = AsyncMock(return_value=UpdateResult(events={}, failures={}))
    monkeypatch.setattr(main, "wordpress", wp)
    return wp


@pytest.mark.asyncio
async def test_edit_rejects_channel_that_is_not_a_thread() -> None:
    ctx = _make_ctx(MagicMock(spec=discord.TextChannel))

    await main.edit(ctx)

    assert "doit être utilisée" in _sent_text(ctx)


@pytest.mark.asyncio
async def test_edit_rejects_thread_without_reservation(reservation_store: MagicMock) -> None:  # pylint: disable=redefined-outer-name
    reservation_store.get.return_value = None
    ctx = _make_ctx(_make_thread())

    await main.edit(ctx)

    assert "Aucune réservation" in _sent_text(ctx)


@pytest.mark.asyncio
async def test_author_can_open_edit_modal() -> None:
    ctx = _make_ctx(_make_thread())

    await main.edit(ctx)

    ctx.response.send_modal.assert_awaited_once()
    modal = ctx.response.send_modal.await_args.args[0]
    assert isinstance(modal, main.EditModal)
    assert modal.name.value == "Test Event"
    assert modal.comment.value == "Ancien commentaire"


@pytest.mark.asyncio
async def test_any_permanent_can_open_edit_modal_for_someone_elses_reservation() -> None:
    ctx = _make_ctx(_make_thread(), author_id=OTHER_ID)

    await main.edit(ctx)

    ctx.response.send_modal.assert_awaited_once()


def _make_edit_modal(thread_id: int = 42, **field_overrides: str) -> main.EditModal:
    target = datetime.date.today() + datetime.timedelta(days=5)
    fields = {
        "name": "Nouveau titre",
        "date": target.isoformat(),
        "start": "10:00",
        "end": "12:00",
        "comment": "Nouveau commentaire",
    }
    fields.update(field_overrides)
    return main.EditModal(
        thread_id=thread_id,
        author="tester",
        author_id=AUTHOR_ID,
        event_type="Jeu Libre",
        **fields,
    )


@pytest.fixture(name="interaction")
def interaction_fixture() -> MagicMock:
    return make_interaction()


@pytest.mark.asyncio
async def test_edit_modal_rejects_invalid_input(interaction: MagicMock) -> None:
    modal = _make_edit_modal(date="n'importe quoi")

    await modal.callback(interaction)

    assert "Données invalides" in interaction.followup.send.await_args.args[0]


@pytest.mark.asyncio
async def test_edit_modal_accepts_a_reservation_that_already_started(
    interaction: MagicMock,
    reservation_store: MagicMock,  # pylint: disable=redefined-outer-name
) -> None:
    """Editing (e.g. extending the end time of) an ongoing or overnight reservation must
    not be rejected just because its date is today or already in the past."""
    thread = _make_thread()
    interaction.client.get_channel.return_value = thread
    yesterday = datetime.date.today() - datetime.timedelta(days=1)
    modal = _make_edit_modal(date=yesterday.isoformat(), end="23:30")

    await modal.callback(interaction)

    interaction.followup.send.assert_awaited_once_with("Réservation mise à jour.", ephemeral=True)
    reservation_store.save.assert_awaited_once()
    assert reservation_store.save.await_args.args[1].event_date == yesterday


@pytest.mark.asyncio
async def test_edit_modal_renames_thread_and_saves(
    interaction: MagicMock,
    reservation_store: MagicMock,  # pylint: disable=redefined-outer-name
) -> None:
    thread = _make_thread()
    interaction.client.get_channel.return_value = thread
    modal = _make_edit_modal()

    await modal.callback(interaction)

    thread.edit.assert_awaited_once()
    assert thread.edit.await_args.kwargs["name"].startswith("[Jeu Libre]")
    reservation_store.save.assert_awaited_once()
    assert reservation_store.save.await_args.args[1].event_title == "Nouveau titre"
    assert reservation_store.save.await_args.args[1].comment == "Nouveau commentaire"
    thread.send.assert_awaited_once()


@pytest.mark.asyncio
async def test_edit_modal_unarchives_thread_when_renaming(interaction: MagicMock) -> None:
    """Threads auto-archive after inactivity; Discord refuses to rename an archived thread
    unless the same request unarchives it."""
    thread = _make_thread()
    interaction.client.get_channel.return_value = thread

    await _make_edit_modal().callback(interaction)

    assert thread.edit.await_args.kwargs["archived"] is False


@pytest.mark.asyncio
async def test_edit_modal_rewrites_starter_message(interaction: MagicMock) -> None:
    thread = _make_thread()
    interaction.client.get_channel.return_value = thread

    await _make_edit_modal().callback(interaction)

    thread.fetch_message.assert_awaited_once_with(42)
    starter = thread.fetch_message.return_value
    starter.edit.assert_awaited_once()
    content = starter.edit.await_args.kwargs["content"]
    assert "Name: Nouveau titre" in content
    assert "Commentaire: Nouveau commentaire" in content


@pytest.mark.asyncio
async def test_edit_modal_still_saves_when_starter_message_is_missing(
    interaction: MagicMock,
    reservation_store: MagicMock,  # pylint: disable=redefined-outer-name
) -> None:
    thread = _make_thread()
    thread.fetch_message.side_effect = discord.NotFound(MagicMock(status=404), "Unknown Message")
    interaction.client.get_channel.return_value = thread

    await _make_edit_modal().callback(interaction)

    reservation_store.save.assert_awaited_once()
    interaction.followup.send.assert_awaited_once_with("Réservation mise à jour.", ephemeral=True)


@pytest.mark.asyncio
async def test_edit_modal_updates_existing_wordpress_events(
    interaction: MagicMock,
    reservation_store: MagicMock,  # pylint: disable=redefined-outer-name
    wordpress: MagicMock,  # pylint: disable=redefined-outer-name
) -> None:
    thread = _make_thread()
    interaction.client.get_channel.return_value = thread
    reservation_store.get_events.return_value = {"site1": 7}
    modal = _make_edit_modal()

    await modal.callback(interaction)

    wordpress.update_calendar_event.assert_awaited_once()
    assert wordpress.update_calendar_event.await_args.kwargs["events"] == {"site1": 7}


@pytest.mark.asyncio
async def test_edit_modal_reports_wordpress_update_failure(
    interaction: MagicMock,
    reservation_store: MagicMock,  # pylint: disable=redefined-outer-name
    wordpress: MagicMock,  # pylint: disable=redefined-outer-name
) -> None:
    thread = _make_thread()
    interaction.client.get_channel.return_value = thread
    reservation_store.get_events.return_value = {"site1": 7}
    wordpress.update_calendar_event.return_value = UpdateResult(
        events={}, failures={"site1": RuntimeError("boom")}
    )
    modal = _make_edit_modal()

    await modal.callback(interaction)

    assert "pour : site1" in thread.send.await_args_list[-1].args[0]


@pytest.mark.asyncio
async def test_edit_modal_handles_missing_thread(interaction: MagicMock) -> None:
    interaction.client.get_channel.return_value = None
    modal = _make_edit_modal()

    await modal.callback(interaction)

    assert "introuvable" in interaction.followup.send.await_args.args[0]


def test_event_calendar_import_is_used_for_update_result() -> None:
    # Guard against the wordpress.UpdateResult shape drifting silently.
    result = UpdateResult(events={"site1": EventCalendar(id=1, url="https://example/1")}, failures={})
    assert result.events["site1"].id == 1


@pytest.mark.asyncio
async def test_edit_modal_credits_the_editor_not_the_author(
    interaction: MagicMock,
    reservation_store: MagicMock,  # pylint: disable=redefined-outer-name
) -> None:
    """When someone other than the author edits a reservation, the edit notice names the
    editor while the thread name and stored author stay the original author's."""
    thread = _make_thread()
    interaction.client.get_channel.return_value = thread
    interaction.user.name = "other_admin"

    await _make_edit_modal().callback(interaction)

    thread.send.assert_awaited_once_with("✏️ Réservation modifiée par other_admin.")
    assert "other_admin" in thread.edit.await_args.kwargs["reason"]
    assert "tester" in thread.edit.await_args.kwargs["name"]
    assert reservation_store.save.await_args.args[1].author_name == "tester"


async def _submit_overlapping_edit(interaction: MagicMock, store: MagicMock) -> OverlapView:
    """Move thread 42 from 10h-12h to 14h-16h, where thread 99 already is; return the buttons shown."""
    interaction.client.get_channel.return_value = _make_thread()
    other = _make_reservation(start_time=datetime.time(15), end_time=datetime.time(18))
    store.list_between.return_value = {42: _make_reservation(), 99: other}
    await _make_edit_modal(start="14:00", end="16:00").callback(interaction)
    view = interaction.followup.send.await_args.kwargs["view"]
    assert isinstance(view, OverlapView)
    return view


async def test_edit_modal_overlap_changes_nothing_and_links_the_existing_thread(
    interaction: MagicMock,
    reservation_store: MagicMock,  # pylint: disable=redefined-outer-name
) -> None:
    await _submit_overlapping_edit(interaction, reservation_store)

    thread = interaction.client.get_channel.return_value
    thread.edit.assert_not_awaited()
    thread.send.assert_not_awaited()
    reservation_store.save.assert_not_awaited()
    interaction.followup.send.assert_awaited_once()
    assert "https://discord.com/channels/1/99" in interaction.followup.send.await_args.args[0]


async def test_edit_force_button_saves_despite_the_overlap(
    interaction: MagicMock,
    reservation_store: MagicMock,  # pylint: disable=redefined-outer-name
) -> None:
    view = await _submit_overlapping_edit(interaction, reservation_store)

    await view.force_button.callback(interaction)

    reservation_store.save.assert_awaited_once()
    assert reservation_store.save.await_args.args[1].start_time == datetime.time(14)
    interaction.client.get_channel.return_value.edit.assert_awaited_once()


async def test_edit_change_button_reopens_the_filled_form(
    interaction: MagicMock,
    reservation_store: MagicMock,  # pylint: disable=redefined-outer-name
) -> None:
    view = await _submit_overlapping_edit(interaction, reservation_store)

    await view.change_button.callback(interaction)

    modal = interaction.response.send_modal.await_args.args[0]
    assert isinstance(modal, main.EditModal)
    assert modal.thread_id == 42
    assert modal.start.value == "14:00"


async def test_edit_modal_does_not_conflict_with_itself(
    interaction: MagicMock,
    reservation_store: MagicMock,  # pylint: disable=redefined-outer-name
) -> None:
    interaction.client.get_channel.return_value = _make_thread()
    reservation_store.list_between.return_value = {42: _make_reservation()}

    await _make_edit_modal(end="13:00").callback(interaction)

    reservation_store.save.assert_awaited_once()


async def test_edit_modal_same_slot_is_not_checked_again(
    interaction: MagicMock,
    reservation_store: MagicMock,  # pylint: disable=redefined-outer-name
) -> None:
    """Fixing the title of an event whose overlap was already accepted must not warn again."""
    interaction.client.get_channel.return_value = _make_thread()
    reservation_store.list_between.return_value = {42: _make_reservation(), 99: _make_reservation()}

    await _make_edit_modal(name="Titre corrigé").callback(interaction)

    reservation_store.save.assert_awaited_once()


async def test_edit_modal_db_unavailable_changes_nothing(
    interaction: MagicMock,
    reservation_store: MagicMock,  # pylint: disable=redefined-outer-name
) -> None:
    thread = _make_thread()
    interaction.client.get_channel.return_value = thread
    reservation_store.get.side_effect = RuntimeError("db down")

    await _make_edit_modal().callback(interaction)

    thread.edit.assert_not_awaited()
    assert "temporairement indisponible" in interaction.followup.send.await_args.args[0]
