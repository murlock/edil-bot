import asyncio
import datetime
import logging
import os
from dataclasses import dataclass

import aiohttp
import dotenv

# Configure logging
logging.basicConfig(level=logging.DEBUG)


@dataclass
class EventCalendar:
    id: int
    slug: str


class Wordpress:
    def __init__(self, url: str, username: str, app_password: str) -> None:
        self.url = url
        self.username = username
        self.app_password = app_password
        self.base_url = f"{url}/wp-json"
        # https://qualif.edil33.fr/wp-json/tribe/events/v1/events
        self.auth = aiohttp.BasicAuth(login=self.username, password=self.app_password)

    def _get_trace_config(self):
        """Create a TraceConfig to log HTTP requests and responses."""
        trace_config = aiohttp.TraceConfig()

        async def on_request_start(session, trace_config_ctx, params):
            logging.debug(f"Request: {params.method} {params.url}")

        async def on_request_end(session, trace_config_ctx, params):
            logging.debug(f"Response: {params.method} {params.url} -> {params.response.status}")

        trace_config.on_request_start.append(on_request_start)
        trace_config.on_request_end.append(on_request_end)
        return trace_config

    async def create_calendar_event(
        self,
        title: str,  # required
        start_date: str,
        end_date: str,
        description: str,  # optional but...
        location: str,
        status: str = "publish",
    ) -> dict:
        url = f"{self.base_url}/tribe/events/v1/events"
        data = {
            "title": title,
            "start_date": start_date,
            "end_date": end_date,
            "description": description,
            "location": location,
            "status": status,
        }
        trace_config = self._get_trace_config()
        async with aiohttp.ClientSession(trace_configs=[trace_config]) as session:
            async with session.post(url, json=data, auth=self.auth) as response:
                if response.status == 201:
                    return await response.json()
                else:
                    raise Exception(f"Failed to create event: {response.status}")

    async def delete_calendar_event(self, event_id: int) -> None:
        url = f"{self.base_url}/events/{event_id}"
        trace_config = self._get_trace_config()
        async with aiohttp.ClientSession(trace_configs=[trace_config]) as session:
            async with session.delete(url, auth=self.auth) as response:
                if response.status == 200:
                    return await response.json()
                else:
                    raise Exception(f"Failed to delete event: {response.status}")


async def main():
    dotenv.load_dotenv(verbose=True)
    url = "https://qualif.edil33.fr"
    username = "murlock"
    app_password = os.getenv("WP_APP")
    wp = Wordpress(url, username=username, app_password=app_password)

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
            location="Online",
        )
        print("Event created:", event)
    except Exception as e:
        print(e)


if __name__ == "__main__":
    print("Running main function...")
    asyncio.run(main())
