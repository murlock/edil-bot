import asyncio
import datetime
import logging
import os
from dataclasses import dataclass
from typing import Any

import aiohttp
import dotenv

# Configure logging
logging.basicConfig(level=logging.DEBUG)


@dataclass
class EventCalendar:
    id: int
    url: str


class BotException(Exception):
    pass


class Wordpress:
    def __init__(self, url: str, username: str, app_password: str, verbose: bool = False) -> None:
        self.url = url
        self.username = username
        self.app_password = app_password
        self.base_url = f"{url}/wp-json"
        # https://qualif.edil33.fr/wp-json/tribe/events/v1/events
        self.auth = aiohttp.BasicAuth(login=self.username, password=self.app_password)
        self.verbose = verbose

    def _get_trace_config(self) -> list[aiohttp.TraceConfig]:
        """Create a TraceConfig to log HTTP requests and responses."""
        if not self.verbose:
            return []

        trace_config = aiohttp.TraceConfig()

        # async def on_request_start(session: Any, trace_config_ctx: Any, params: Any) -> None:
        #     logging.debug(f"Request: {params.method} {params.url}")

        async def on_request_end(_session: Any, _trace_config_ctx: Any, params: Any) -> None:
            logging.debug("Response: %s %s -> %d", params.method, params.url, params.response.status)

        # trace_config.on_request_start.append(on_request_start)
        trace_config.on_request_end.append(on_request_end)
        return [trace_config]

    def _create_event_from_response(self, data: dict[str, Any]) -> EventCalendar:
        """Create an EventCalendar object from the response data."""
        return EventCalendar(
            id=data["id"],
            url=data["url"],
        )

    async def create_calendar_event(
        self,
        title: str,  # required
        start_date: str,
        end_date: str,
        description: str,  # optional but...
        location: int,
        status: str = "publish",
    ) -> EventCalendar:
        url = f"{self.base_url}/tribe/events/v1/events"
        data = {
            "title": title,
            "start_date": start_date,
            "end_date": end_date,
            "description": description,
            "venue": location,
            "status": status,
            "show_map": True,
            "show_map_link": True,
        }
        traces = self._get_trace_config()
        async with aiohttp.ClientSession(trace_configs=traces) as session:
            async with session.post(url, json=data, auth=self.auth) as response:
                if response.status == 201:
                    data = await response.json()
                    return self._create_event_from_response(data)
                raise BotException(f"Failed to create event: {response.status}")

    async def delete_calendar_event(self, event_id: int) -> None:
        url = f"{self.base_url}/tribe/events/v1/events/{event_id}"
        traces = self._get_trace_config()
        async with aiohttp.ClientSession(trace_configs=traces) as session:
            async with session.delete(url, auth=self.auth) as response:
                if response.status == 200:
                    return await response.json()
                raise BotException(f"Failed to delete event: {response.status}")


@dataclass
class CreateResult:
    """Outcome of creating an event across every configured WordPress site."""

    events: dict[str, EventCalendar]
    failures: dict[str, Exception]


@dataclass
class DeleteResult:
    """Outcome of deleting an event across every site it was created on."""

    succeeded: list[str]
    failures: dict[str, Exception]


class WordpressMulti:
    """Fans out calendar event creation/deletion across multiple WordPress sites.

    Each site can fail independently (network issue, one instance down, etc.): callers
    get back per-site results and decide what to persist and how to warn, rather than
    this class deciding to roll everything back on a partial failure.
    """

    def __init__(self, sites: dict[str, Wordpress], venues: dict[str, int]) -> None:
        if not sites:
            raise ValueError("WordpressMulti requires at least one configured site.")
        if sites.keys() != venues.keys():
            raise ValueError("Every WordPress site must have a matching venue configured.")
        self.sites = sites
        self.venues = venues

    @property
    def site_keys(self) -> list[str]:
        return list(self.sites.keys())

    async def create_calendar_event(
        self,
        title: str,
        start_date: str,
        end_date: str,
        description: str,
        status: str = "publish",
    ) -> CreateResult:
        async def _create(site_key: str) -> EventCalendar:
            return await self.sites[site_key].create_calendar_event(
                title=title,
                start_date=start_date,
                end_date=end_date,
                description=description,
                location=self.venues[site_key],
                status=status,
            )

        results = await asyncio.gather(
            *(_create(site_key) for site_key in self.site_keys), return_exceptions=True
        )

        events: dict[str, EventCalendar] = {}
        failures: dict[str, Exception] = {}
        for site_key, result in zip(self.site_keys, results):
            if isinstance(result, BaseException):
                assert isinstance(result, Exception)
                failures[site_key] = result
            else:
                events[site_key] = result
        return CreateResult(events=events, failures=failures)

    async def delete_calendar_event(self, events: dict[str, int]) -> DeleteResult:
        """Delete the given per-site event ids. Sites not present in `events` are skipped
        (e.g. creation failed there in the first place, so there is nothing to delete)."""

        async def _delete(site_key: str, event_id: int) -> None:
            await self.sites[site_key].delete_calendar_event(event_id)

        site_keys = list(events.keys())
        results = await asyncio.gather(
            *(_delete(site_key, events[site_key]) for site_key in site_keys), return_exceptions=True
        )

        succeeded: list[str] = []
        failures: dict[str, Exception] = {}
        for site_key, result in zip(site_keys, results):
            if isinstance(result, Exception):
                failures[site_key] = result
            else:
                succeeded.append(site_key)
        return DeleteResult(succeeded=succeeded, failures=failures)


async def main():
    dotenv.load_dotenv(verbose=True)
    url = os.getenv("WP_URL", "")
    username = os.getenv("WP_USERNAME", "")
    app_password = os.getenv("WP_APP_PASSWORD", "")
    wp = Wordpress(url, username=username, app_password=app_password, verbose=True)

    now = datetime.datetime.now()
    start = now.strftime(r"%Y/%m/%d") + "T16:00"
    end = now.strftime(r"%Y/%m/%d") + "T18:00"

    # IDEA: ajout du lien discord pour la discussion
    try:
        event = await wp.create_calendar_event(
            title="Test Event",
            start_date=start,
            end_date=end,
            description="This is a test event.",
            location=152,
        )
        print("Event created:", event)
    except BotException as e:
        print("==> bot has met an error", e)
        return
    except Exception as e:
        print(e)
        raise

    input("press enter to delete the event")

    await wp.delete_calendar_event(event.id)
    print("Event deleted:", event.id)


if __name__ == "__main__":
    print("Running main function...")
    asyncio.run(main())
