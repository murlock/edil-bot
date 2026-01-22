from unittest.mock import AsyncMock, MagicMock, patch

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

    # Mock the HTTP response
    mock_response = AsyncMock()
    mock_response.status = 201
    mock_response.json = AsyncMock(
        return_value={
            "id": 1,
            "title": "Test Event",
            "url": "https://qualif.edil33.fr/event/test-event-3/",
        }
    )
    mock_response.text = AsyncMock(return_value="")
    mock_response.__aenter__ = AsyncMock(return_value=mock_response)
    mock_response.__aexit__ = AsyncMock(return_value=None)

    # Mock the request method (used by _make_request_with_retry)
    mock_request = MagicMock(return_value=mock_response)

    event_data = EventData(
        title="Test Event",
        start_date="2023-10-01T10:00:00",
        end_date="2023-10-01T12:00:00",
        description="This is a test event.",
        location=1,
    )

    with patch.object(wp, "_make_request_with_retry", return_value=mock_response):
        event = await wp.create_calendar_event(event_data)

    assert event == EventCalendar(id=1, url="https://qualif.edil33.fr/event/test-event-3/")
