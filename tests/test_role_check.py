"""Only members holding the ROLE_ALLOWED_ID role ("permanents") may run /ouverture, /edit, /annulation and /tag.

/tag is covered in test_tag_command.py."""

from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from bot import main
from bot.forms import EventTypeView
from tests.factories import make_member, make_reservation

AUTHOR_ID = 111
OTHER_ID = 222
BOT_USER_ID = 333


@pytest.fixture(name="reservation_store", autouse=True)
def reservation_store_fixture(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    store = MagicMock()
    store.get = AsyncMock(return_value=make_reservation(AUTHOR_ID))
    store.get_events = AsyncMock(return_value={})
    store.delete = AsyncMock()
    monkeypatch.setattr(main, "reservations", store)
    return store


@pytest.fixture(name="wordpress", autouse=True)
def wordpress_fixture(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    wp = MagicMock()
    wp.delete_calendar_event = AsyncMock()
    monkeypatch.setattr(main, "wordpress", wp)
    return wp


def _make_thread() -> MagicMock:
    thread = MagicMock(spec=discord.Thread)
    thread.id = 42
    thread.owner_id = BOT_USER_ID
    thread.edit = AsyncMock()
    thread.send = AsyncMock()
    return thread


def _make_ctx(author: discord.User | discord.Member | MagicMock, thread: MagicMock | None = None) -> MagicMock:
    thread = thread if thread is not None else _make_thread()
    ctx = MagicMock(spec=discord.ApplicationContext)
    ctx.author = author
    ctx.channel = thread
    ctx.bot = MagicMock()
    ctx.bot.user.id = BOT_USER_ID
    ctx.response.send_message = AsyncMock()
    ctx.response.send_modal = AsyncMock()
    return ctx


def _assert_only_refused(ctx: MagicMock) -> None:
    ctx.response.send_message.assert_awaited_once_with(main.NOT_ALLOWED_MESSAGE, ephemeral=True)
    ctx.response.send_modal.assert_not_called()


# --- parse_role_id / has_allowed_role ---------------------------------------------------------


@pytest.mark.parametrize("raw", [None, "", "   ", "abc", "12a", "-5", "0", "1.5"])
def test_parse_role_id_rejects_missing_or_invalid(raw: str | None) -> None:
    assert main.parse_role_id(raw) is None


def test_parse_role_id_accepts_numeric_id() -> None:
    assert main.parse_role_id(" 123456789012345678 ") == 123456789012345678


def test_has_allowed_role_true_for_member_with_role() -> None:
    assert main.has_allowed_role(make_member(AUTHOR_ID))


def test_has_allowed_role_false_for_member_without_role() -> None:
    assert not main.has_allowed_role(make_member(AUTHOR_ID, has_role=False))


def test_has_allowed_role_false_for_non_member() -> None:
    # Outside a guild (e.g. a DM) the caller is a plain User with no roles.
    user = MagicMock(spec=discord.User)
    user.id = AUTHOR_ID
    assert not main.has_allowed_role(user)


def test_has_allowed_role_false_when_role_not_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main, "ROLE_ALLOWED_ID", None)
    assert not main.has_allowed_role(make_member(AUTHOR_ID))


# --- /ouverture -------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ouverture_refused_without_role() -> None:
    ctx = _make_ctx(make_member(AUTHOR_ID, has_role=False))

    await main.reserve(ctx)

    _assert_only_refused(ctx)


@pytest.mark.asyncio
async def test_ouverture_shows_event_type_choice_with_role() -> None:
    ctx = _make_ctx(make_member(AUTHOR_ID))

    await main.reserve(ctx)

    ctx.response.send_message.assert_awaited_once()
    assert isinstance(ctx.response.send_message.await_args.kwargs["view"], EventTypeView)


# --- /edit ------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_edit_refused_without_role_even_for_author(reservation_store: MagicMock) -> None:
    ctx = _make_ctx(make_member(AUTHOR_ID, has_role=False))

    await main.edit(ctx)

    _assert_only_refused(ctx)
    reservation_store.get.assert_not_called()


@pytest.mark.asyncio
async def test_edit_opens_modal_with_role() -> None:
    ctx = _make_ctx(make_member(OTHER_ID))

    await main.edit(ctx)

    ctx.response.send_modal.assert_awaited_once()


# --- /annulation ------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_annulation_refused_without_role_even_for_author(
    reservation_store: MagicMock, wordpress: MagicMock
) -> None:
    thread = _make_thread()
    ctx = _make_ctx(make_member(AUTHOR_ID, has_role=False), thread)

    await main.cancel(ctx)

    _assert_only_refused(ctx)
    reservation_store.get.assert_not_called()
    reservation_store.delete.assert_not_called()
    wordpress.delete_calendar_event.assert_not_called()
    thread.edit.assert_not_called()


@pytest.mark.asyncio
async def test_annulation_closes_someone_elses_thread_with_role(reservation_store: MagicMock) -> None:
    thread = _make_thread()
    ctx = _make_ctx(make_member(OTHER_ID), thread)

    await main.cancel(ctx)

    thread.edit.assert_awaited_once_with(archived=True, locked=True, reason="Réservation annulée.")
    reservation_store.delete.assert_awaited_once_with(thread.id)


@pytest.mark.asyncio
async def test_annulation_refused_for_non_member() -> None:
    user = MagicMock(spec=discord.User)
    user.id = AUTHOR_ID
    ctx = _make_ctx(user)

    await main.cancel(ctx)

    _assert_only_refused(ctx)


@pytest.mark.asyncio
async def test_annulation_rejects_channel_that_is_not_a_thread(reservation_store: MagicMock) -> None:
    ctx = _make_ctx(make_member(AUTHOR_ID), MagicMock(spec=discord.TextChannel))

    await main.cancel(ctx)

    ctx.response.send_message.assert_awaited_once()
    assert "doit être utilisée dans un thread" in ctx.response.send_message.await_args.args[0]
    reservation_store.delete.assert_not_called()


# --- startup ----------------------------------------------------------------------------------


def test_main_refuses_to_start_without_role(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main, "TOKEN", "test-token")
    monkeypatch.setattr(main, "ROLE_ALLOWED_ID", None)
    run = MagicMock()
    monkeypatch.setattr(main.bot, "run", run)

    with pytest.raises(SystemExit) as exc_info:
        main.main()

    assert exc_info.value.code == 1
    run.assert_not_called()
