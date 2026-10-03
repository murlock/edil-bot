import datetime
import os

import pytest

os.environ.setdefault("DISCORD_TOKEN", "test-token")

from bot.main import ReservationModal, parse_time_input  # noqa: E402


def _make_modal(start: str, end: str) -> ReservationModal:
    target = datetime.date.today() + datetime.timedelta(days=5)
    return ReservationModal(
        author="tester",
        author_id=1,
        event_type="Jeu Libre",
        name="Test Event",
        date=target.isoformat(),
        start=start,
        end=end,
        comment="",
    )


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("14:30", datetime.time(14, 30)),
        ("14h30", datetime.time(14, 30)),
        ("14h", datetime.time(14, 0)),
        ("9h", datetime.time(9, 0)),
        ("09:00", datetime.time(9, 0)),
        ("14", datetime.time(14, 0)),
        (" 14 h 30 ", datetime.time(14, 30)),
    ],
)
def test_parse_time_input_accepts_valid_formats(value: str, expected: datetime.time) -> None:
    assert parse_time_input(value) == expected


@pytest.mark.parametrize("value", ["25:00", "14:99", "24h", "abc", ""])
def test_parse_time_input_rejects_invalid_formats(value: str) -> None:
    assert parse_time_input(value) is None


@pytest.mark.asyncio
async def test_modal_accepts_hour_only_time_format() -> None:
    modal = _make_modal(start="14h", end="16h")

    errors = modal.get_errors()

    assert errors == []
    assert modal.start_time == datetime.time(14, 0)
    assert modal.end_time == datetime.time(16, 0)


@pytest.mark.asyncio
async def test_modal_rejects_invalid_time_format() -> None:
    modal = _make_modal(start="not a time", end="16h")

    errors = modal.get_errors()

    assert any(error.startswith("Les heures de début et de fin doivent être au format") for error in errors)
    assert modal.start_time is None
    assert modal.end_time is None


@pytest.mark.asyncio
async def test_modal_rejects_start_after_end_with_mixed_formats() -> None:
    modal = _make_modal(start="16h", end="14:00")

    errors = modal.get_errors()

    assert "L'heure de début doit être avant l'heure de fin." in errors
