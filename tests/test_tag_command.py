from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from bot import main
from bot.db import Reservation
from tests.factories import make_member

AUTHOR_ID = 111
OTHER_ID = 222


def _forum_tag(tag_id: int, name: str) -> discord.ForumTag:
    tag = discord.ForumTag(name=name, emoji="🎲")
    tag.id = tag_id
    return tag


def _make_thread(applied: list[discord.ForumTag] | None = None) -> MagicMock:
    thread = MagicMock(spec=discord.Thread)
    thread.id = 42
    thread.applied_tags = applied or []
    thread.parent = MagicMock(spec=discord.ForumChannel)
    thread.parent.available_tags = [
        _forum_tag(1, "Jeu Libre"),
        _forum_tag(2, "Tournoi"),
        _forum_tag(3, "Ouvert"),
        _forum_tag(4, "Famille"),
        _forum_tag(5, "Soirée"),
        _forum_tag(6, "Extra"),
    ]
    thread.edit = AsyncMock()
    return thread


def _make_ctx(thread: discord.abc.Messageable, author_id: int = AUTHOR_ID, has_role: bool = True) -> MagicMock:
    ctx = MagicMock(spec=discord.ApplicationContext)
    ctx.channel = thread
    ctx.author = make_member(author_id, has_role=has_role)
    ctx.response.send_message = AsyncMock()
    return ctx


def _sent_text(ctx: MagicMock) -> str:
    ctx.response.send_message.assert_awaited_once()
    return str(ctx.response.send_message.await_args.args[0])


@pytest.fixture(autouse=True)
def reservation_store(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Replace the DB-backed store with a mock that returns a reservation owned by AUTHOR_ID."""
    store = MagicMock()
    store.get = AsyncMock(
        return_value=Reservation(
            author_id=AUTHOR_ID,
            author_name="tester",
            event_title="Test",
            event_type="Jeu Libre",
            event_date=None,
            start_time=None,
            end_time=None,
            comment="",
        )
    )
    monkeypatch.setattr(main, "reservations", store)
    return store


@pytest.mark.asyncio
async def test_tag_rejects_channel_that_is_not_a_forum_thread() -> None:
    ctx = _make_ctx(MagicMock(spec=discord.TextChannel))

    await main.tag.callback(ctx, "Tournoi")

    assert "doit être utilisée" in _sent_text(ctx)


@pytest.mark.asyncio
async def test_tag_rejects_thread_without_reservation(reservation_store: MagicMock) -> None:  # pylint: disable=redefined-outer-name
    reservation_store.get.return_value = None
    thread = _make_thread()
    ctx = _make_ctx(thread)

    await main.tag.callback(ctx, "Tournoi")

    assert "Aucune réservation" in _sent_text(ctx)
    thread.edit.assert_not_awaited()


@pytest.mark.asyncio
async def test_tag_refused_without_role_even_for_author(reservation_store: MagicMock) -> None:  # pylint: disable=redefined-outer-name
    thread = _make_thread()
    ctx = _make_ctx(thread, has_role=False)

    await main.tag.callback(ctx, "Tournoi")

    ctx.response.send_message.assert_awaited_once_with(main.NOT_ALLOWED_MESSAGE, ephemeral=True)
    reservation_store.get.assert_not_called()
    thread.edit.assert_not_awaited()


@pytest.mark.asyncio
async def test_author_can_add_tag() -> None:
    thread = _make_thread()
    ctx = _make_ctx(thread)

    await main.tag.callback(ctx, "Tournoi")

    thread.edit.assert_awaited_once()
    applied = thread.edit.await_args.kwargs["applied_tags"]
    assert [tag.name for tag in applied] == ["Tournoi"]
    assert "ajouté" in _sent_text(ctx)


@pytest.mark.asyncio
async def test_any_permanent_can_add_tag_to_someone_elses_reservation() -> None:
    thread = _make_thread()
    ctx = _make_ctx(thread, author_id=OTHER_ID)

    await main.tag.callback(ctx, "Tournoi")

    thread.edit.assert_awaited_once()


@pytest.mark.asyncio
async def test_new_tag_is_appended_to_existing_tags() -> None:
    thread = _make_thread(applied=[_forum_tag(1, "Jeu Libre")])
    ctx = _make_ctx(thread)

    await main.tag.callback(ctx, "Tournoi")

    applied = thread.edit.await_args.kwargs["applied_tags"]
    assert [tag.name for tag in applied] == ["Jeu Libre", "Tournoi"]


@pytest.mark.asyncio
async def test_unknown_tag_is_rejected() -> None:
    thread = _make_thread()
    ctx = _make_ctx(thread)

    await main.tag.callback(ctx, "Inexistant")

    assert "Tag inconnu" in _sent_text(ctx)
    thread.edit.assert_not_awaited()


@pytest.mark.asyncio
async def test_already_applied_tag_is_rejected() -> None:
    thread = _make_thread(applied=[_forum_tag(2, "Tournoi")])
    ctx = _make_ctx(thread)

    await main.tag.callback(ctx, "Tournoi")

    assert "déjà ajouté" in _sent_text(ctx)
    thread.edit.assert_not_awaited()


@pytest.mark.asyncio
async def test_sixth_tag_is_rejected() -> None:
    applied = [_forum_tag(i, f"T{i}") for i in range(10, 10 + main.MAX_APPLIED_TAGS)]
    thread = _make_thread(applied=applied)
    ctx = _make_ctx(thread)

    await main.tag.callback(ctx, "Tournoi")

    assert "plus de" in _sent_text(ctx)
    thread.edit.assert_not_awaited()


@pytest.mark.asyncio
async def test_autocomplete_matches_case_insensitively() -> None:
    thread = _make_thread()
    ctx = MagicMock(spec=discord.AutocompleteContext)
    ctx.interaction.channel = thread
    ctx.value = "SOI"

    assert await main.tag_autocomplete(ctx) == ["Soirée"]


@pytest.mark.asyncio
async def test_autocomplete_empty_outside_forum_thread() -> None:
    ctx = MagicMock(spec=discord.AutocompleteContext)
    ctx.interaction.channel = MagicMock(spec=discord.TextChannel)
    ctx.value = ""

    assert await main.tag_autocomplete(ctx) == []
