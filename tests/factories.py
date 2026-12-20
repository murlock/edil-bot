import datetime
from unittest.mock import AsyncMock, MagicMock

import discord

from bot.db import Reservation
from bot.main import ReservationModal


def make_reservation_modal(date: str, start: str = "10:00", end: str = "12:00") -> ReservationModal:
    return ReservationModal(
        author="tester",
        author_id=1,
        event_type="Jeu Libre",
        name="Test Event",
        date=date,
        start=start,
        end=end,
        comment="",
    )


TEST_ROLE_ID = 999


def make_role(role_id: int) -> MagicMock:
    role = MagicMock(spec=discord.Role)
    role.id = role_id
    return role


def make_member(member_id: int, has_role: bool = True) -> MagicMock:
    """A guild member that holds the permanent role (TEST_ROLE_ID) unless has_role is False."""
    member = MagicMock(spec=discord.Member)
    member.id = member_id
    member.name = "tester"
    member.roles = [make_role(1), make_role(TEST_ROLE_ID)] if has_role else [make_role(1)]
    return member


def make_reservation(author_id: int, **overrides: object) -> Reservation:
    """A complete reservation five days from now, owned by author_id."""
    fields: dict[str, object] = {
        "author_name": "tester",
        "event_title": "Test Event",
        "event_type": "Jeu Libre",
        "event_date": datetime.date.today() + datetime.timedelta(days=5),
        "start_time": datetime.time(10, 0),
        "end_time": datetime.time(12, 0),
        "comment": "",
    }
    fields.update(overrides)
    return Reservation(author_id=author_id, **fields)  # type: ignore[arg-type]  # test-only overrides


def make_interaction() -> MagicMock:
    """A Discord interaction by "tester" in guild 1, recording every reply."""
    interaction = MagicMock()
    interaction.user.name = "tester"
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    interaction.guild_id = 1
    interaction.response.edit_message = AsyncMock()
    interaction.response.send_modal = AsyncMock()
    return interaction
