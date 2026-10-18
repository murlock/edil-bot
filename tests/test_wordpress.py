from collections.abc import Iterator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.wordpress import BotException, EventCalendar, Wordpress, WordpressMulti


def get_wordpress() -> Wordpress:
    return Wordpress(
        url="https://example.com",
        username="test_user",
        app_password="test_password",
    )


@pytest.fixture(name="post")
def post_fixture() -> Iterator[MagicMock]:
    with patch("aiohttp.ClientSession.post") as post:
        yield post


@pytest.mark.asyncio
async def test_create_event(post: MagicMock) -> None:
    post.return_value.__aenter__.return_value.status = 201
    post.return_value.__aenter__.return_value.json.return_value = {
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


@pytest.mark.asyncio
async def test_update_event(post: MagicMock) -> None:
    post.return_value.__aenter__.return_value.status = 200
    post.return_value.__aenter__.return_value.json.return_value = {
        "id": 1,
        "title": "Updated Event",
        "url": "https://qualif.edil33.fr/event/updated-event/",
    }

    wp = get_wordpress()
    event = await wp.update_calendar_event(
        event_id=1,
        title="Updated Event",
        start_date="2023-10-01T11:00:00",
        end_date="2023-10-01T13:00:00",
        description="Updated description.",
    )
    assert event == EventCalendar(id=1, url="https://qualif.edil33.fr/event/updated-event/")


def _fake_multi(site2_fails: bool = False) -> tuple[WordpressMulti, dict[str, AsyncMock]]:
    """A WordpressMulti wired to mocked Wordpress instances instead of real HTTP calls."""
    site1 = MagicMock(spec=Wordpress)
    site1.create_calendar_event = AsyncMock(return_value=EventCalendar(id=1, url="https://site1.example/1"))
    site1.update_calendar_event = AsyncMock(return_value=EventCalendar(id=1, url="https://site1.example/1"))
    site1.delete_calendar_event = AsyncMock(return_value=None)

    site2 = MagicMock(spec=Wordpress)
    if site2_fails:
        site2.create_calendar_event = AsyncMock(side_effect=BotException("boom"))
        site2.update_calendar_event = AsyncMock(side_effect=BotException("boom"))
        site2.delete_calendar_event = AsyncMock(side_effect=BotException("boom"))
    else:
        site2.create_calendar_event = AsyncMock(return_value=EventCalendar(id=2, url="https://site2.example/2"))
        site2.update_calendar_event = AsyncMock(return_value=EventCalendar(id=2, url="https://site2.example/2"))
        site2.delete_calendar_event = AsyncMock(return_value=None)

    multi = WordpressMulti(sites={"site1": site1, "site2": site2}, venues={"site1": 10, "site2": 20})
    return multi, {"site1": site1, "site2": site2}


@pytest.mark.asyncio
async def test_multi_create_calls_every_site_with_its_own_venue() -> None:
    multi, mocks = _fake_multi()
    result = await multi.create_calendar_event(
        title="Test", start_date="2023-10-01T10:00", end_date="2023-10-01T12:00", description="desc"
    )
    assert result.failures == {}
    assert result.events == {
        "site1": EventCalendar(id=1, url="https://site1.example/1"),
        "site2": EventCalendar(id=2, url="https://site2.example/2"),
    }
    assert mocks["site1"].create_calendar_event.call_args.kwargs["location"] == 10
    assert mocks["site2"].create_calendar_event.call_args.kwargs["location"] == 20


@pytest.mark.asyncio
async def test_multi_create_reports_partial_failure_without_dropping_success() -> None:
    multi, _ = _fake_multi(site2_fails=True)
    result = await multi.create_calendar_event(
        title="Test", start_date="2023-10-01T10:00", end_date="2023-10-01T12:00", description="desc"
    )
    assert result.events == {"site1": EventCalendar(id=1, url="https://site1.example/1")}
    assert set(result.failures) == {"site2"}
    assert isinstance(result.failures["site2"], BotException)


@pytest.mark.asyncio
async def test_multi_update_only_targets_sites_with_an_event_id() -> None:
    multi, mocks = _fake_multi()
    result = await multi.update_calendar_event(
        events={"site1": 1},
        title="Test",
        start_date="2023-10-01T10:00",
        end_date="2023-10-01T12:00",
        description="desc",
    )
    assert result.failures == {}
    assert result.events == {"site1": EventCalendar(id=1, url="https://site1.example/1")}
    mocks["site1"].update_calendar_event.assert_awaited_once_with(
        event_id=1, title="Test", start_date="2023-10-01T10:00", end_date="2023-10-01T12:00", description="desc"
    )
    mocks["site2"].update_calendar_event.assert_not_awaited()


@pytest.mark.asyncio
async def test_multi_update_reports_partial_failure() -> None:
    multi, _ = _fake_multi(site2_fails=True)
    result = await multi.update_calendar_event(
        events={"site1": 1, "site2": 2},
        title="Test",
        start_date="2023-10-01T10:00",
        end_date="2023-10-01T12:00",
        description="desc",
    )
    assert result.events == {"site1": EventCalendar(id=1, url="https://site1.example/1")}
    assert set(result.failures) == {"site2"}


@pytest.mark.asyncio
async def test_multi_delete_only_targets_sites_with_an_event_id() -> None:
    multi, mocks = _fake_multi()
    result = await multi.delete_calendar_event({"site1": 1})
    assert result.succeeded == ["site1"]
    assert result.failures == {}
    mocks["site1"].delete_calendar_event.assert_awaited_once_with(1)
    mocks["site2"].delete_calendar_event.assert_not_awaited()


@pytest.mark.asyncio
async def test_multi_delete_reports_partial_failure() -> None:
    multi, _ = _fake_multi(site2_fails=True)
    result = await multi.delete_calendar_event({"site1": 1, "site2": 2})
    assert result.succeeded == ["site1"]
    assert set(result.failures) == {"site2"}


def test_multi_requires_matching_venues() -> None:
    with pytest.raises(ValueError):
        WordpressMulti(sites={"site1": get_wordpress()}, venues={})


def test_multi_requires_at_least_one_site() -> None:
    with pytest.raises(ValueError):
        WordpressMulti(sites={}, venues={})
