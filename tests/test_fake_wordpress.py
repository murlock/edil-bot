from collections.abc import Awaitable, Callable
from pathlib import Path

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from bot.wordpress import BotException, EventCalendar, Wordpress
from scripts.fake_wordpress import create_app
from scripts.sync_site1_to_site2 import ANY_STATUS, Event, fetch_events

ServerFactory = Callable[[web.Application], Awaitable[TestServer]]


def make_client(server: TestServer, site: str = "site1") -> Wordpress:
    return Wordpress(url=str(server.make_url(f"/{site}")), username="", app_password="")


async def create(wordpress: Wordpress, title: str = "Opening", venue: int = 152) -> EventCalendar:
    return await wordpress.create_calendar_event(
        title=title,
        start_date="2026-01-10 16:00:00",
        end_date="2026-01-10 18:00:00",
        description="Some text",
        location=venue,
    )


async def list_events(wordpress: Wordpress, venue: int | None = None) -> list[Event]:
    async with aiohttp.ClientSession() as session:
        return await fetch_events(session, wordpress, status=ANY_STATUS, venue=venue)


async def test_crud(aiohttp_server: ServerFactory, tmp_path: Path) -> None:
    wordpress = make_client(await aiohttp_server(create_app(tmp_path / "events.json")))

    created = await create(wordpress)
    updated = await wordpress.update_calendar_event(
        created.id, "Renamed", "2026-01-11 16:00:00", "2026-01-11 18:00:00", "Other text"
    )
    assert updated == created

    [event] = await list_events(wordpress)
    assert (event.id, event.title, event.description) == (created.id, "Renamed", "Other text")
    assert f"{event.start:%Y-%m-%d %H:%M}" == "2026-01-11 16:00"

    async with aiohttp.ClientSession(headers=wordpress.auth_headers) as session:
        async with session.get(created.url) as response:
            assert response.status == 200
            assert (await response.json())["venue"] == {"id": 152}  # kept by the partial update

    await wordpress.delete_calendar_event(created.id)
    assert await list_events(wordpress) == []
    with pytest.raises(BotException, match="404"):
        await wordpress.delete_calendar_event(created.id)
    with pytest.raises(BotException, match="404"):
        await wordpress.update_calendar_event(
            created.id, "Gone", "2026-01-11 16:00:00", "2026-01-11 18:00:00", "Text"
        )


async def test_sites_are_isolated(aiohttp_server: ServerFactory, tmp_path: Path) -> None:
    server = await aiohttp_server(create_app(tmp_path / "events.json"))
    site1, site2 = make_client(server, "site1"), make_client(server, "site2")

    event = await create(site1)

    assert await list_events(site2) == []
    with pytest.raises(BotException, match="404"):
        await site2.delete_calendar_event(event.id)


async def test_events_and_ids_survive_a_restart(aiohttp_server: ServerFactory, tmp_path: Path) -> None:
    data_file = tmp_path / "events.json"
    before = make_client(await aiohttp_server(create_app(data_file)))
    kept, deleted = await create(before, "Kept"), await create(before, "Deleted")
    await before.delete_calendar_event(deleted.id)

    after = make_client(await aiohttp_server(create_app(data_file)))

    assert [event.id for event in await list_events(after)] == [kept.id]
    assert (await create(after)).id not in (kept.id, deleted.id)


async def test_list_paginates_and_filters_by_venue(aiohttp_server: ServerFactory, tmp_path: Path) -> None:
    wordpress = make_client(await aiohttp_server(create_app(tmp_path / "events.json")))
    for number in range(51):  # one more than the page size of fetch_events
        await create(wordpress, f"Event {number}")
    await create(wordpress, "Elsewhere", venue=7)

    assert len(await list_events(wordpress)) == 52
    assert [event.title for event in await list_events(wordpress, venue=7)] == ["Elsewhere"]


@pytest.mark.parametrize(
    "payload",
    [
        {"start_date": "2026-01-10 16:00:00", "end_date": "2026-01-10 18:00:00"},
        {"title": "T", "start_date": "not a date", "end_date": "2026-01-10 18:00:00"},
        {
            "title": "T",
            "start_date": "2026-01-10 16:00:00",
            "end_date": "2026-01-10 18:00:00",
            "description": "",
        },
        ["not an object"],
    ],
)
async def test_invalid_payload_is_rejected(
    aiohttp_server: ServerFactory, tmp_path: Path, payload: dict[str, str] | list[str]
) -> None:
    wordpress = make_client(await aiohttp_server(create_app(tmp_path / "events.json")))
    async with aiohttp.ClientSession(headers=wordpress.auth_headers) as session:
        async with session.post(f"{wordpress.base_url}/tribe/events/v1/events", json=payload) as response:
            assert response.status == 400
    assert await list_events(wordpress) == []


async def test_write_without_credentials_is_rejected(aiohttp_server: ServerFactory, tmp_path: Path) -> None:
    wordpress = make_client(await aiohttp_server(create_app(tmp_path / "events.json")))
    async with aiohttp.ClientSession() as session:
        async with session.post(f"{wordpress.base_url}/tribe/events/v1/events", json={}) as response:
            assert response.status == 401
