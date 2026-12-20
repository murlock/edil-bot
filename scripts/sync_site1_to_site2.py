#!/usr/bin/env python3
"""One-time copy of WordPress (The Events Calendar) events from site 1 to site 2.

Only events held at WP_SITE1_VENUE are copied; they are created at WP_SITE2_VENUE.
Existing events are detected by reading site 2 itself, never the bot database:

* same title and same start: already there, skipped;
* different title, but overlapping a site 2 event that has no counterpart on site 1:
  probably the same event renamed or moved, so it is reported and NOT created.

Nothing is written without --apply. It is safe to run again after a partial failure.
Images, categories, tags and organizers are not copied.

Examples:
    # Show what would be created.
    uv run python -m scripts.sync_site1_to_site2 --since 2026-09-01

    # Actually create the events on site 2.
    uv run python -m scripts.sync_site1_to_site2 --since 2026-09-01 --apply
"""

import argparse
import asyncio
import datetime
import html
import sys
from collections.abc import Sequence
from dataclasses import dataclass

import aiohttp
import dotenv

from bot.wordpress import BotException, Wordpress, load_sites_from_env

PER_PAGE = 50
# The API only lists upcoming events unless given an explicit range.
RANGE_START = "2000-01-01"
RANGE_END = "2100-01-01"
# Unpublished events on site 2 count as existing too.
ANY_STATUS = "publish,draft,pending,private,future"


@dataclass(frozen=True)
class Event:
    id: int
    title: str
    start: datetime.datetime
    end: datetime.datetime
    description: str
    all_day: bool

    @property
    def key(self) -> tuple[str, datetime.datetime]:
        return " ".join(self.title.casefold().split()), self.start

    def overlaps(self, other: "Event") -> bool:
        return self.start == other.start or (self.start < other.end and other.start < self.end)

    def __str__(self) -> str:
        return f"{self.start:%Y-%m-%d %H:%M} -> {self.end:%Y-%m-%d %H:%M}  {self.title} (id={self.id})"


@dataclass(frozen=True)
class Plan:
    to_create: list[Event]
    existing: list[Event]
    conflicts: list[tuple[Event, Event]]  # (site 1 event, site 2 event it probably duplicates)


def parse_event(data: object) -> Event:
    """Validate one event of the API response."""
    if not isinstance(data, dict):
        raise BotException(f"Unexpected event in API response: {data!r}")
    event_id, title, description = data.get("id"), data.get("title"), data.get("description")
    start, end = data.get("start_date"), data.get("end_date")
    if not (
        isinstance(event_id, int)
        and isinstance(title, str)
        and isinstance(description, str)
        and isinstance(start, str)
        and isinstance(end, str)
    ):
        raise BotException(f"Unexpected event in API response: {data!r}")
    return Event(
        id=event_id,
        title=html.unescape(title),  # the API returns titles with entities, e.g. "&rsquo;"
        start=datetime.datetime.fromisoformat(start),
        end=datetime.datetime.fromisoformat(end),
        description=description,
        all_day=data.get("all_day") is True,
    )


async def fetch_events(
    session: aiohttp.ClientSession, site: Wordpress, *, status: str, venue: int | None = None
) -> list[Event]:
    """Fetch every event of a site, raising rather than returning an incomplete list."""
    params = {
        "start_date": RANGE_START,
        "end_date": RANGE_END,
        "per_page": str(PER_PAGE),
        "status": status,
    }
    if venue is not None:
        params["venue"] = str(venue)

    events: dict[int, Event] = {}
    page = 1
    while True:
        async with session.get(
            f"{site.base_url}/tribe/events/v1/events",
            params={**params, "page": str(page)},
            headers=site.auth_headers,
        ) as response:
            if response.status != 200:
                body = await response.text()
                raise BotException(f"Failed to list events on {site.url}: {response.status} {body}")
            data = await response.json()
        if not isinstance(data, dict) or not isinstance(data.get("events"), list):
            raise BotException(f"Unexpected event list from {site.url}")
        total, total_pages = data.get("total"), data.get("total_pages")
        if not isinstance(total, int) or not isinstance(total_pages, int):
            raise BotException(f"Missing pagination totals from {site.url}")

        for item in data["events"]:
            event = parse_event(item)
            events[event.id] = event
        if page >= total_pages:
            break
        page += 1

    if len(events) != total:
        raise BotException(f"Incomplete event list from {site.url}: got {len(events)} of {total}")
    return sorted(events.values(), key=lambda event: (event.start, event.id))


def build_plan(source: Sequence[Event], target: Sequence[Event], since: datetime.date | None = None) -> Plan:
    """Decide what to create. `source` must be the full list, even when `since` is set."""
    source_keys = {event.key for event in source}
    unmatched_target = [event for event in target if event.key not in source_keys]
    seen = {event.key for event in target}
    plan = Plan(to_create=[], existing=[], conflicts=[])
    for event in source:
        if since is not None and event.start.date() < since:
            continue
        if event.key in seen:
            plan.existing.append(event)
            continue
        conflict = next((other for other in unmatched_target if event.overlaps(other)), None)
        if conflict is not None:
            plan.conflicts.append((event, conflict))
            continue
        seen.add(event.key)  # site 1 may itself hold the same event twice
        plan.to_create.append(event)
    return plan


async def create_event(session: aiohttp.ClientSession, site: Wordpress, event: Event, venue: int) -> int:
    """Create the event and return its new id.

    Wordpress.create_calendar_event is not used because it cannot create all-day events.
    """
    payload: dict[str, str | int | bool] = {
        "title": event.title,
        "start_date": f"{event.start:%Y-%m-%d %H:%M:%S}",
        "end_date": f"{event.end:%Y-%m-%d %H:%M:%S}",
        "all_day": event.all_day,
        "venue": venue,
        "status": "publish",
        "show_map": True,
        "show_map_link": True,
    }
    if event.description:  # the API rejects an empty description, but accepts a missing one
        payload["description"] = event.description
    async with session.post(
        f"{site.base_url}/tribe/events/v1/events", json=payload, headers=site.auth_headers
    ) as response:
        if response.status != 201:
            raise BotException(f"HTTP {response.status} {await response.text()}")
        return parse_event(await response.json()).id


def print_plan(plan: Plan) -> None:
    print(f"Already on site 2: {len(plan.existing)}")
    print(f"\nProbable duplicates, NOT created, check by hand: {len(plan.conflicts)}")
    for event, other in plan.conflicts:
        print(f"  site1 {event}\n  site2 {other}\n")
    print(f"To create on site 2: {len(plan.to_create)}")
    for event in plan.to_create:
        print(f"  {event}")


async def sync(since: datetime.date | None, apply: bool) -> int:
    wordpress = load_sites_from_env()
    if "site2" not in wordpress.sites:
        print("WP_SITE2_URL is not set.", file=sys.stderr)
        return 1
    site1, site2 = wordpress.sites["site1"], wordpress.sites["site2"]

    async with aiohttp.ClientSession() as session:
        try:
            source = await fetch_events(session, site1, status="publish", venue=wordpress.venues["site1"])
            target = await fetch_events(session, site2, status=ANY_STATUS)
        except (BotException, aiohttp.ClientError, TimeoutError) as exc:
            print(f"Cannot read events, nothing was created: {exc!r}", file=sys.stderr)
            return 1

        print(f"{site1.url} -> {site2.url}")
        plan = build_plan(source, target, since)
        print_plan(plan)
        if not apply:
            print("\nDry run: nothing was created. Add --apply to create these events.")
            return 0

        failures = 0
        for event in plan.to_create:
            try:
                new_id = await create_event(session, site2, event, wordpress.venues["site2"])
            except (BotException, aiohttp.ClientError, TimeoutError) as exc:
                failures += 1
                print(f"FAILED {event}: {exc!r}", file=sys.stderr)
            else:
                print(f"created id={new_id}: {event}")

    print(f"\nCreated {len(plan.to_create) - failures}, failed {failures}.")
    return 1 if failures else 0


def main() -> None:
    dotenv.load_dotenv(verbose=True)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--since",
        type=datetime.date.fromisoformat,
        help="Only copy events starting on or after this date (YYYY-MM-DD). Default: the whole history.",
    )
    parser.add_argument("--apply", action="store_true", help="Create the events. Default: dry run.")
    args = parser.parse_args()
    sys.exit(asyncio.run(sync(args.since, args.apply)))


if __name__ == "__main__":
    main()
