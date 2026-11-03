import datetime

import pytest

from bot import main
from bot.main import ReservationModal
from tests.factories import make_reservation_modal


def _make_modal(date: str, start: str = "10:00", end: str = "12:00") -> ReservationModal:
    return make_reservation_modal(date=date, start=start, end=end)


# The production value may be 0 (limit disabled), so the limit tests pin their own.
ADVANCE_DAYS = 90


@pytest.fixture(name="advance_limit")
def advance_limit_fixture(monkeypatch: pytest.MonkeyPatch) -> int:
    monkeypatch.setattr(main, "MAX_RESERVATION_ADVANCE_DAYS", ADVANCE_DAYS)
    return ADVANCE_DAYS


@pytest.mark.asyncio
async def test_valid_iso_date_is_accepted() -> None:
    target = datetime.date.today() + datetime.timedelta(days=5)
    modal = _make_modal(target.isoformat())

    errors = modal.get_errors()

    assert not errors
    assert modal.parsed_date == target


@pytest.mark.asyncio
async def test_natural_language_french_date_is_parsed() -> None:
    modal = _make_modal("demain")

    errors = modal.get_errors()

    assert not errors
    assert modal.parsed_date == datetime.date.today() + datetime.timedelta(days=1)


@pytest.mark.asyncio
async def test_today_is_accepted() -> None:
    modal = _make_modal(datetime.date.today().isoformat())

    errors = modal.get_errors()

    assert not errors
    assert modal.parsed_date == datetime.date.today()


@pytest.mark.asyncio
async def test_past_date_is_rejected() -> None:
    yesterday = datetime.date.today() - datetime.timedelta(days=1)
    modal = _make_modal(yesterday.isoformat())

    errors = modal.get_errors()

    assert "La date doit être dans le futur." in errors
    assert modal.parsed_date is None


@pytest.mark.asyncio
async def test_date_at_max_advance_boundary_is_accepted(advance_limit: int) -> None:
    boundary = datetime.date.today() + datetime.timedelta(days=advance_limit)
    modal = _make_modal(boundary.isoformat())

    errors = modal.get_errors()

    assert not errors
    assert modal.parsed_date == boundary


@pytest.mark.asyncio
async def test_date_beyond_max_advance_is_rejected(advance_limit: int) -> None:
    too_far = datetime.date.today() + datetime.timedelta(days=advance_limit + 1)
    modal = _make_modal(too_far.isoformat())

    errors = modal.get_errors()

    assert f"La date doit être dans les {advance_limit} prochains jours." in errors
    assert modal.parsed_date is None


@pytest.mark.asyncio
async def test_zero_max_advance_disables_the_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main, "MAX_RESERVATION_ADVANCE_DAYS", 0)
    far_future = datetime.date.today() + datetime.timedelta(days=1000)
    modal = _make_modal(far_future.isoformat())

    errors = modal.get_errors()

    assert not errors
    assert modal.parsed_date == far_future


@pytest.mark.asyncio
async def test_unparseable_date_is_rejected() -> None:
    modal = _make_modal("not a date at all")

    errors = modal.get_errors()

    assert any(error.startswith("Date invalide.") for error in errors)
    assert modal.parsed_date is None
