from unittest.mock import MagicMock

import discord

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
