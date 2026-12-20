#!/usr/bin/env python3
"""Fake WordPress (The Events Calendar) REST API for development, never for production.

Implements create, read, list, update and delete of events, with just enough of the
real API's behaviour for the bot and the scripts in this directory. The first path
segment is the site, so one server stands in for several independent sites:

    WP_SITE1_URL=http://localhost:8180/site1
    WP_SITE2_URL=http://localhost:8180/site2

Any basic auth credentials are accepted. Events are kept in a JSON file, so that the
event ids stored in the bot database stay valid across restarts.

Examples:
    uv run python -m scripts.fake_wordpress --data /tmp/fake-wordpress.json
    curl http://localhost:8180/site1/wp-json/tribe/events/v1/events
"""

import argparse
import datetime
import json
from collections.abc import Awaitable, Callable
from pathlib import Path

from aiohttp import web

EVENTS_PATH = "/{site}/wp-json/tribe/events/v1/events"
EVENT_PATH = EVENTS_PATH + r"/{event_id:\d+}"
REQUIRED_FIELDS = ("title", "start_date", "end_date")

type JsonValue = str | int | float | bool | None | list[JsonValue] | dict[str, JsonValue]
type JsonObject = dict[str, JsonValue]


class EventStore:
    """Events of every site, written to a JSON file after each change."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.next_id = 1  # shared by all sites and never reused, so a mixed-up id gives a 404
        self.sites: dict[str, dict[int, JsonObject]] = {}
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            self.next_id = data["next_id"]
            self.sites = {
                site: {event["id"]: event for event in events} for site, events in data["sites"].items()
            }

    def events(self, site: str) -> dict[int, JsonObject]:
        return self.sites.setdefault(site, {})

    def create(self, site: str, fields: JsonObject) -> JsonObject:
        event: JsonObject = {"description": "", "status": "publish", "all_day": False, **fields}
        event["id"] = self.next_id
        self.events(site)[self.next_id] = event
        self.next_id += 1
        self.save()
        return event

    def save(self) -> None:
        data = {
            "next_id": self.next_id,
            "sites": {site: list(events.values()) for site, events in self.sites.items()},
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


STORE = web.AppKey("store", EventStore)


def error(status: int, message: str) -> web.Response:
    return web.json_response({"message": message, "data": {"status": status}}, status=status)


def event_json(request: web.Request, event: JsonObject) -> JsonObject:
    path = EVENTS_PATH.format(site=request.match_info["site"])
    return {**event, "url": f"{request.url.origin()}{path}/{event['id']}"}


def parse_date(value: object) -> datetime.datetime | None:
    try:
        return datetime.datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


async def read_fields(request: web.Request) -> JsonObject | str:
    """Return the validated fields of the request body, or an error message."""
    try:
        body = await request.json()
    except ValueError:
        return "Invalid JSON body"
    if not isinstance(body, dict):
        return "The body must be a JSON object"
    for name in ("title", "description"):  # the real API rejects an empty description too
        if name in body and not (isinstance(body[name], str) and body[name]):
            return f"Invalid parameter: {name}"
    for name in ("start_date", "end_date"):
        if name in body and parse_date(body[name]) is None:
            return f"Invalid parameter: {name}"
    fields: JsonObject = {name: value for name, value in body.items() if name not in ("id", "url")}
    if "venue" in fields:  # sent as an id, returned as an object
        fields["venue"] = {"id": fields["venue"]}
    return fields


async def list_events(request: web.Request) -> web.Response:
    query = request.query
    try:
        page, per_page = int(query.get("page", "1")), int(query.get("per_page", "10"))
        venue = int(query["venue"]) if "venue" in query else None
        # Like the real API, only list upcoming events by default.
        start = datetime.datetime.fromisoformat(query.get("start_date", f"{datetime.date.today()}"))
        end = datetime.datetime.fromisoformat(query.get("end_date", "9999-12-31"))
    except ValueError as exc:
        return error(400, str(exc))
    if page < 1 or per_page < 1:
        return error(400, "page and per_page must be positive")
    statuses = query.get("status", "publish").split(",")

    found: list[tuple[datetime.datetime, JsonObject]] = []
    for event in request.app[STORE].events(request.match_info["site"]).values():
        event_start, event_end = parse_date(event["start_date"]), parse_date(event["end_date"])
        if event_start is None or event_end is None or event_end < start or event_start > end:
            continue
        if event["status"] in statuses and (venue is None or event.get("venue") == {"id": venue}):
            found.append((event_start, event))
    found.sort(key=lambda item: item[0])

    selected = found[(page - 1) * per_page : page * per_page]
    return web.json_response(
        {
            "events": [event_json(request, event) for _, event in selected],
            "total": len(found),
            "total_pages": -(-len(found) // per_page),
        }
    )


async def create_event(request: web.Request) -> web.Response:
    fields = await read_fields(request)
    if isinstance(fields, str):
        return error(400, fields)
    missing = [name for name in REQUIRED_FIELDS if name not in fields]
    if missing:
        return error(400, f"Missing parameter(s): {', '.join(missing)}")
    event = request.app[STORE].create(request.match_info["site"], fields)
    return web.json_response(event_json(request, event), status=201)


async def handle_event(request: web.Request) -> web.Response:
    """Read, update or delete a single event."""
    store = request.app[STORE]
    events = store.events(request.match_info["site"])
    event_id = int(request.match_info["event_id"])
    if event_id not in events:
        return error(404, "The requested event ID does not exist")
    event = events[event_id]
    if request.method == "DELETE":
        del events[event_id]
        store.save()
    elif request.method != "GET":
        fields = await read_fields(request)
        if isinstance(fields, str):
            return error(400, fields)
        event.update(fields)
        store.save()
    return web.json_response(event_json(request, event))


@web.middleware
async def require_auth(
    request: web.Request, handler: Callable[[web.Request], Awaitable[web.StreamResponse]]
) -> web.StreamResponse:
    if request.method != "GET" and not request.headers.get("Authorization", "").startswith("Basic "):
        return error(401, "Sorry, you are not allowed to do that")
    return await handler(request)


def create_app(data_file: Path) -> web.Application:
    app = web.Application(middlewares=[require_auth])
    app[STORE] = EventStore(data_file)
    app.router.add_get(EVENTS_PATH, list_events)
    app.router.add_post(EVENTS_PATH, create_event)
    app.router.add_get(EVENT_PATH, handle_event)
    app.router.add_delete(EVENT_PATH, handle_event)
    for method in ("POST", "PUT", "PATCH"):  # WordPress accepts all three for an update
        app.router.add_route(method, EVENT_PATH, handle_event)
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8180)
    parser.add_argument("--data", type=Path, required=True, help="JSON file holding the events.")
    args = parser.parse_args()
    web.run_app(create_app(args.data), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
