from typing import Any
from unittest.mock import patch

import aiohttp
import pytest

from bot.wordpress import EventCalendar, EventData, Wordpress


def get_wordpress() -> Wordpress:
    return Wordpress(
        url="https://example.com",
        username="test_user",
        app_password="test_password",
    )


@pytest.mark.asyncio
async def test_create_event() -> None:
    """Test creating a calendar event."""
    wp = get_wordpress()

    # Mock the return value - _make_request_with_retry now returns a tuple
    # (status_code, response_data, response_text, headers)
    mock_response_data: dict[str, Any] = {
        "id": 1,
        "title": "Test Event",
        "url": "https://qualif.edil33.fr/event/test-event-3/",
    }
    mock_return_value: tuple[int, dict[str, Any], str, dict[str, str]] = (
        201,  # status_code
        mock_response_data
    )

    event_data = EventData(
        title="Test Event",
        start_date="2023-10-01T10:00:00",
        end_date="2023-10-01T12:00:00",
        description="This is a test event.",
        location=1,
    )

    with patch.object(wp, "_make_request_with_retry", return_value=mock_return_value):
        event = await wp.create_calendar_event(event_data)

    assert event == EventCalendar(id=1, url="https://qualif.edil33.fr/event/test-event-3/")


@pytest.mark.asyncio
async def test_delete_event() -> None:
    """Test deleting a calendar event."""
    wp = get_wordpress()

    # Mock successful deletion (status 200)
    mock_return_value: tuple[int, dict[str, Any], str, dict[str, str]] = (
        200,  # status_code
        {},  # response_data
    )

    with patch.object(wp, "_make_request_with_retry", return_value=mock_return_value):
        # Should not raise an exception
        await wp.delete_calendar_event(123)


@pytest.mark.asyncio
async def test_delete_event_not_found() -> None:
    """Test deleting a non-existent event (404)."""
    wp = get_wordpress()

    # Mock 404 response - raise_for_status() will raise ClientResponseError for 404
    # but we handle 404 specially (treat as success - event already deleted)
    # Create a minimal exception with just the attributes we need
    class MockClientResponseError(aiohttp.ClientResponseError):
        def __init__(self) -> None:
            # Create minimal valid ClientResponseError
            request_info = aiohttp.RequestInfo(
                url="", method="DELETE", headers={}, real_url=""  # type: ignore[arg-type]
            )
            super().__init__(
                request_info=request_info,
                history=(),  # type: ignore[arg-type]
                status=404,
                message="Event not found",
            )

    mock_error = MockClientResponseError()

    with patch.object(wp, "_make_request_with_retry", side_effect=mock_error):
        # Should not raise an exception (404 is handled as success - event already deleted)
        await wp.delete_calendar_event(999)
