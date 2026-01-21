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


@dataclass
class EventData:
    """Data for creating a calendar event."""

    title: str
    start_date: str
    end_date: str
    description: str
    location: int
    status: str = "publish"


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

    async def create_calendar_event(self, event_data: EventData) -> EventCalendar:
        """Create a calendar event in WordPress."""
        url = f"{self.base_url}/tribe/events/v1/events"
        data = {
            "title": event_data.title,
            "start_date": event_data.start_date,
            "end_date": event_data.end_date,
            "description": event_data.description,
            "venue": event_data.location,
            "status": event_data.status,
            "show_map": True,
            "show_map_link": True,
        }
        traces = self._get_trace_config()
        async with aiohttp.ClientSession(trace_configs=traces) as session:
            async with session.post(url, json=data, auth=self.auth) as response:
                if response.status == 201:
                    response_data = await response.json()
                    return self._create_event_from_response(response_data)
                raise BotException(f"Failed to create event: {response.status}")

    async def delete_calendar_event(self, event_id: int) -> None:
        url = f"{self.base_url}/tribe/events/v1/events/{event_id}"
        traces = self._get_trace_config()
        async with aiohttp.ClientSession(trace_configs=traces) as session:
            async with session.delete(url, auth=self.auth) as response:
                if response.status == 200:
                    return await response.json()
                raise BotException(f"Failed to delete event: {response.status}")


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
        event_data = EventData(
            title="Test Event",
            start_date=start,
            end_date=end,
            description="This is a test event.",
            location=152,
        )
        event = await wp.create_calendar_event(event_data)
        print("Event created:", event)
    except BotException as e:
        print("==> bot has met an error", e)
    except Exception as e:
        print(e)
        raise

    input("press enter to delete the event")

    await wp.delete_calendar_event(event.id)
    print("Event deleted:", event.id)


if __name__ == "__main__":
    print("Running main function...")
    asyncio.run(main())
