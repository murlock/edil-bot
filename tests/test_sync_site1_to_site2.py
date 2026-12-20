import datetime
from collections.abc import Awaitable, Callable

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from scripts.sync_site1_to_site2 import Event, build_plan, sync

EVENTS_PATH = "/wp-json/tribe/events/v1/events"
ServerFactory = Callable[[web.Application], Awaitable[TestServer]]


def make_event(event_id: int, title: str, start: str = "2026-12-12 14:00", hours: int = 4) -> Event:
    begin = datetime.datetime.fromisoformat(start)
    return Event(
        id=event_id,
        title=title,
        start=begin,
        end=begin + datetime.timedelta(hours=hours),
        description="",
        all_day=False,
    )


def test_plan_skips_existing_event_ignoring_case_and_spacing() -> None:
    source = make_event(1, "Soirée  JDR")
    plan = build_plan([source], [make_event(9, "soirée jdr")])
    assert plan.existing == [source]
    assert not plan.to_create


def test_plan_creates_same_title_on_another_date() -> None:
    source = [make_event(1, "JDR", "2026-12-15 19:00"), make_event(2, "JDR", "2026-12-17 19:00")]
    plan = build_plan(source, [make_event(9, "JDR", "2026-12-15 19:00")])
    assert plan.to_create == [source[1]]


@pytest.mark.parametrize("start", ["2026-12-12 14:00", "2026-12-12 15:00"])
def test_plan_reports_renamed_event_instead_of_creating_it(start: str) -> None:
    source, target = make_event(1, "Pot de fin d'année"), make_event(9, "Journée Noël", start)
    plan = build_plan([source], [target])
    assert plan.conflicts == [(source, target)]
    assert not plan.to_create


def test_plan_creates_parallel_event_when_the_other_one_is_matched() -> None:
    source = [make_event(1, "Tournoi"), make_event(2, "JDR")]
    plan = build_plan(source, [make_event(9, "Tournoi")])
    assert plan.to_create == [source[1]]
    assert not plan.conflicts


def test_plan_creates_source_duplicates_once() -> None:
    plan = build_plan([make_event(1, "Ligue"), make_event(2, "Ligue")], [])
    assert [event.id for event in plan.to_create] == [1]


def test_plan_since_excludes_older_events() -> None:
    source = [make_event(1, "Old", "2025-01-01 10:00"), make_event(2, "New", "2026-12-12 00:00")]
    plan = build_plan(source, [], since=datetime.date(2026, 12, 12))
    assert plan.to_create == [source[1]]


class FakeSite:
    """In-memory Events Calendar API, serving one event per page."""

    def __init__(self, events: list[dict[str, object]]) -> None:
        self.events = events
        self.queries: list[dict[str, str]] = []
        self.posts: list[dict[str, object]] = []

    async def list_events(self, request: web.Request) -> web.Response:
        self.queries.append(dict(request.query))
        page = int(request.query["page"])
        return web.json_response(
            {"events": self.events[page - 1 : page], "total": len(self.events), "total_pages": len(self.events)}
        )

    async def create(self, request: web.Request) -> web.Response:
        payload = await request.json()
        if payload.get("description") == "":  # the real API rejects it, but accepts a missing description
            return web.json_response({"code": "rest_invalid_param"}, status=400)
        self.posts.append(payload)
        created = {"description": "", **payload, "id": 1000 + len(self.posts)}
        self.events.append(created)
        return web.json_response(created, status=201)

    def app(self) -> web.Application:
        app = web.Application()
        app.router.add_get(EVENTS_PATH, self.list_events)
        app.router.add_post(EVENTS_PATH, self.create)
        return app


def api_event(event_id: int, title: str, day: str, all_day: bool = False) -> dict[str, object]:
    return {
        "id": event_id,
        "title": title,
        "description": "<p>Hello</p>",
        "start_date": f"{day} 00:00:00" if all_day else f"{day} 19:00:00",
        "end_date": f"{day} 23:59:59",
        "all_day": all_day,
    }


@pytest.fixture(name="sites")
async def sites_fixture(
    aiohttp_server: ServerFactory, monkeypatch: pytest.MonkeyPatch
) -> tuple[FakeSite, FakeSite]:
    site1 = FakeSite(
        [
            api_event(1, "Soirée JDR", "2026-12-15"),
            api_event(2, "L&rsquo;AG", "2026-12-16", all_day=True),
        ]
    )
    site2 = FakeSite([api_event(9, "Soirée JDR", "2026-12-15")])
    for prefix, site, venue in (("WP_SITE1", site1, "152"), ("WP_SITE2", site2, "12")):
        server = await aiohttp_server(site.app())
        monkeypatch.setenv(f"{prefix}_URL", str(server.make_url("")).rstrip("/"))
        monkeypatch.setenv(f"{prefix}_USERNAME", "bot")
        monkeypatch.setenv(f"{prefix}_APP_PASSWORD", "secret")
        monkeypatch.setenv(f"{prefix}_VENUE", venue)
    return site1, site2


async def test_dry_run_creates_nothing(sites: tuple[FakeSite, FakeSite]) -> None:
    assert await sync(since=None, apply=False) == 0
    assert not sites[0].posts
    assert not sites[1].posts


async def test_apply_creates_missing_events_once(sites: tuple[FakeSite, FakeSite]) -> None:
    site1, site2 = sites
    assert await sync(since=None, apply=True) == 0
    assert await sync(since=None, apply=True) == 0  # a second run must find the event created by the first

    assert not site1.posts
    assert site2.posts == [
        {
            "title": "L’AG",
            "start_date": "2026-12-16 00:00:00",
            "end_date": "2026-12-16 23:59:59",
            "all_day": True,
            "description": "<p>Hello</p>",
            "venue": 12,
            "status": "publish",
            "show_map": True,
            "show_map_link": True,
        }
    ]
    assert {query["venue"] for query in site1.queries} == {"152"}
    assert all("venue" not in query for query in site2.queries)


async def test_apply_creates_event_without_description(sites: tuple[FakeSite, FakeSite]) -> None:
    site1, site2 = sites
    site1.events = [{**api_event(3, "Permanence", "2026-12-17"), "description": ""}]

    assert await sync(since=None, apply=True) == 0
    assert [post["title"] for post in site2.posts] == ["Permanence"]


async def test_unreadable_target_creates_nothing(
    sites: tuple[FakeSite, FakeSite], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WP_SITE2_URL", "http://127.0.0.1:1")
    assert await sync(since=None, apply=True) == 1
    assert not sites[1].posts
