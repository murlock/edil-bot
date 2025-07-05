from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.wordpress import EventCalendar, Wordpress


def get_wordpress() -> Wordpress:
    return Wordpress(
        url="https://example.com",
        username="test_user",
        app_password="test_password",
    )


@pytest.mark.asyncio
async def test_create_event_without_helper():
    wp = Wordpress(
        url="https://example.com",
        username="test_user",
        app_password="test_password",
    )

    mock_response = AsyncMock()
    mock_response.status = 201
    mock_response.json = AsyncMock(
        return_value={
            "id": 1,
            "url": "https://qualif.edil33.fr/event/test-event-3/",
        }
    )

    with patch("aiohttp.ClientSession", new_callable=MagicMock) as mock_session_cls:
        mock_session_instance = MagicMock()
        mock_session_cls.return_value.__aenter__.return_value = mock_session_instance

        # Mock the post method to return an async context manager yielding mock_response
        mock_post_ctx_mgr = MagicMock()
        mock_post_ctx_mgr.__aenter__ = AsyncMock(return_value=mock_response)
        mock_post_ctx_mgr.__aexit__ = AsyncMock(return_value=None)
        mock_session_instance.post.return_value = mock_post_ctx_mgr

        event = await wp.create_calendar_event(
            title="Test Event",
            start_date="2023-10-01T10:00:00",
            end_date="2023-10-01T12:00:00",
            description="This is a test event.",
            location=1,
        )
        assert event == EventCalendar(id=1, url="https://qualif.edil33.fr/event/test-event-3/")


@pytest.mark.asyncio
async def test_create_event_with_aresponses(aresponses):
    # Mock the endpoint your Wordpress class will call
    aresponses.add(
        "example.com",
        "/wp-json/tribe/events/v1/events",
        "POST",
        aresponses.Response(
            status=201,
            text='{"id": 1, "url": "https://qualif.edil33.fr/event/test-event-3/"}',
            headers={"Content-Type": "application/json"},
        ),
    )

    wp = Wordpress(
        url="https://example.com",
        username="test_user",
        app_password="test_password",
    )

    event = await wp.create_calendar_event(
        title="Test Event",
        start_date="2023-10-01T10:00:00",
        end_date="2023-10-01T12:00:00",
        description="This is a test event.",
        location=1,
    )
    assert event == EventCalendar(id=1, url="https://qualif.edil33.fr/event/test-event-3/")
