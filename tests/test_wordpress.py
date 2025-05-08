from unittest.mock import MagicMock

import aiohttp
import pytest

from bot.wordpress import EventCalendar, Wordpress


def get_wordpress() -> Wordpress:
    return Wordpress(
        url="https://example.com",
        username="test_user",
        app_password="test_password",
    )


@pytest.mark.asyncio
async def test_create_event() -> None:
    mock = aiohttp.ClientSession
    mock.post = MagicMock()  # type: ignore[method-assign]
    mock.post.return_value.__aenter__.return_value.status = 201
    mock.post.return_value.__aenter__.return_value.json.return_value = {
        "id": 1,
        "title": "Test Event",
        "url": "https://qualif.edil33.fr/event/test-event-3/",
    }

    wp = get_wordpress()
    event = await wp.create_calendar_event(
        title="Test Event",
        start_date="2023-10-01T10:00:00",
        end_date="2023-10-01T12:00:00",
        description="This is a test event.",
        location=1,
    )
    assert event == EventCalendar(id=1, url="https://qualif.edil33.fr/event/test-event-3/")
