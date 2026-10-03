import datetime
import os

import pytest

os.environ.setdefault("DISCORD_TOKEN", "test-token")

from bot.main import MAX_RESERVATION_ADVANCE_DAYS, ReservationModal  # noqa: E402


def _make_modal(date: str, start: str = "10:00", end: str = "12:00") -> ReservationModal:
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


@pytest.mark.asyncio
async def test_valid_iso_date_is_accepted() -> None:
    target = datetime.date.today() + datetime.timedelta(days=5)
    modal = _make_modal(target.isoformat())

    errors = modal.get_errors()

    assert errors == []
    assert modal.parsed_date == target


@pytest.mark.asyncio
async def test_natural_language_french_date_is_parsed() -> None:
    modal = _make_modal("demain")

    errors = modal.get_errors()

    assert errors == []
    assert modal.parsed_date == datetime.date.today() + datetime.timedelta(days=1)


@pytest.mark.asyncio
async def test_today_is_accepted() -> None:
    modal = _make_modal(datetime.date.today().isoformat())

    errors = modal.get_errors()

    assert errors == []
    assert modal.parsed_date == datetime.date.today()


@pytest.mark.asyncio
async def test_past_date_is_rejected() -> None:
    yesterday = datetime.date.today() - datetime.timedelta(days=1)
    modal = _make_modal(yesterday.isoformat())

    errors = modal.get_errors()

    assert "La date doit être dans le futur." in errors
    assert modal.parsed_date is None


@pytest.mark.asyncio
async def test_date_at_max_advance_boundary_is_accepted() -> None:
    boundary = datetime.date.today() + datetime.timedelta(days=MAX_RESERVATION_ADVANCE_DAYS)
    modal = _make_modal(boundary.isoformat())

    errors = modal.get_errors()

    assert errors == []
    assert modal.parsed_date == boundary


@pytest.mark.asyncio
async def test_date_beyond_max_advance_is_rejected() -> None:
    too_far = datetime.date.today() + datetime.timedelta(days=MAX_RESERVATION_ADVANCE_DAYS + 1)
    modal = _make_modal(too_far.isoformat())

    errors = modal.get_errors()

    assert f"La date doit être dans les {MAX_RESERVATION_ADVANCE_DAYS} prochains jours." in errors
    assert modal.parsed_date is None


@pytest.mark.asyncio
async def test_unparseable_date_is_rejected() -> None:
    modal = _make_modal("not a date at all")

    errors = modal.get_errors()

    assert any(error.startswith("Date invalide.") for error in errors)
    assert modal.parsed_date is None
