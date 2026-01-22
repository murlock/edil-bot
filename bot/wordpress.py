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

logger = logging.getLogger(__name__)

# Enable aiohttp debug logging
aiohttp_logger = logging.getLogger("aiohttp")
aiohttp_logger.setLevel(logging.DEBUG)
# Enable aiohttp client and connector debug logs
logging.getLogger("aiohttp.client").setLevel(logging.DEBUG)
logging.getLogger("aiohttp.connector").setLevel(logging.DEBUG)
logging.getLogger("aiohttp.access").setLevel(logging.DEBUG)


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
    """Base exception for bot errors."""

    def __init__(self, message: str, user_message: str | None = None) -> None:
        super().__init__(message)
        self.user_message = user_message or message


class WordPressAPIError(BotException):
    """Exception raised when WordPress API calls fail."""

    def __init__(self, message: str, status_code: int | None = None, user_message: str | None = None) -> None:
        super().__init__(message, user_message)
        self.status_code = status_code


class WordPressConnectionError(BotException):
    """Exception raised when connection to WordPress fails."""

    def __init__(self, message: str, user_message: str | None = None) -> None:
        default_user_message = "Unable to connect to WordPress. Please try again in a few moments."
        super().__init__(message, user_message or default_user_message)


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

    async def _make_request_with_retry(
        self,
        method: str,
        url: str,
        **kwargs: Any,
    ) -> tuple[int, dict[str, Any] | None]:
        """Make an HTTP request.

        Returns:
            tuple: (status_code, response_data (dict or None))
        """
        try:
            timeout = aiohttp.ClientTimeout(total=30)  # 30 second timeout
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.request(method, url, **kwargs) as response:
                    # Read response body while still in context
                    response_data: dict[str, Any] | None = None

                    try:
                        # Read as text first
                        response_data = await response.json()
                    except Exception as read_error: # pylint: disable=broad-exception-caught
                        logger.warning(
                            "Could not read response body: %s (type: %s)",
                            read_error,
                            type(read_error).__name__,
                        )

                    # Raise exception for non-2xx status codes
                    response.raise_for_status()

                    return (response.status, response_data or None)

        except aiohttp.ClientResponseError:
            # Re-raise ClientResponseError to be handled by caller
            raise
        except aiohttp.ClientConnectionError as e:
            raise WordPressConnectionError(
                f"Connection error: {str(e)}",
                user_message="WordPress connection error. Please try again.",
            ) from e
        except aiohttp.ClientError as e:
            raise WordPressConnectionError(
                f"Client error: {str(e)}",
                user_message="WordPress connection error. Please try again.",
            ) from e
        except asyncio.TimeoutError as e:
            raise WordPressConnectionError(
                f"Request timeout: {str(e)}",
                user_message="Request timed out. Please try again.",
            ) from e

    async def create_calendar_event(self, event_data: EventData) -> EventCalendar:
        """Create a calendar event in WordPress with retry logic."""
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

        try:
            status_code, response_data = await self._make_request_with_retry(
                "POST", url, json=data, auth=self.auth
            )

            # Log response status
            logger.info("WordPress API response status: %d for POST %s", status_code, url)

            # Try to get event ID from response data
            if response_data:
                event_id_raw = response_data.get("id")
                if event_id_raw and isinstance(event_id_raw, int):
                    event_id = int(event_id_raw)
                    event_url = response_data.get("url", "")
                    logger.info("Successfully created WordPress event: %s", event_id)
                    return EventCalendar(id=event_id, url=event_url)

            # Event was created but we can't get the ID
            logger.warning("Event created (201) but response missing event ID")
            raise WordPressAPIError(
                "Event created but response missing event ID",
                status_code=201,
                user_message="Event was created but we couldn't retrieve its ID. Please check WordPress.",
            )

        except aiohttp.ClientResponseError as e:
            # Convert ClientResponseError to WordPressAPIError with appropriate messages
            status_code = e.status
            error_body = e.message or "(no error message)"

            logger.error(
                "Failed to create WordPress event. Status: %d, Response: %s",
                status_code,
                error_body,
            )

            # Map specific status codes to user-friendly messages
            user_messages: dict[int, str] = {
                401: "WordPress authentication error. Please contact an administrator.",
                403: "Insufficient permissions to create an event.",
                404: "WordPress API is not available. Please contact an administrator.",
                429: "Too many requests. Please wait a few moments.",
            }

            raise WordPressAPIError(
                f"Failed to create event: HTTP {status_code}",
                status_code=status_code,
                user_message=user_messages.get(status_code, "Erreur lors de la création de l'événement WordPress."),
            ) from e
        except (WordPressAPIError, WordPressConnectionError):
            raise
        except Exception as e:
            logger.exception(
                "Unexpected error creating WordPress event. URL: %s, Error type: %s, Error: %s",
                url,
                type(e).__name__,
                str(e),
            )
            raise WordPressAPIError(
                f"Unexpected error: {str(e)}",
                status_code=None,
                user_message="An unexpected error occurred. Please contact an administrator.",
            ) from e

    async def delete_calendar_event(self, event_id: int) -> None:
        """Delete a calendar event in WordPress."""
        url = f"{self.base_url}/tribe/events/v1/events/{event_id}"

        try:
            status_code, _response_data = await self._make_request_with_retry(
                "DELETE", url, auth=self.auth
            )

            logger.info("Successfully deleted WordPress event: %d (status: %d)", event_id, status_code)

        except aiohttp.ClientResponseError as e:
            # 404 means event doesn't exist - consider it deleted
            if e.status == 404:
                logger.warning("Event %d not found in WordPress (may have been already deleted)", event_id)
                return

            # Convert other ClientResponseError to WordPressAPIError
            status_code = e.status
            user_messages: dict[int, str] = {
                401: "WordPress authentication error.",
                403: "Insufficient permissions to delete the event.",
            }

            logger.error(
                "Failed to delete WordPress event %d. Status: %d, Response: %s",
                event_id,
                status_code,
                e.message or "(no error message)",
            )

            raise WordPressAPIError(
                f"Failed to delete event: HTTP {status_code}",
                status_code=status_code,
                user_message=user_messages.get(status_code, "Error deleting WordPress event."),
            ) from e
        except (WordPressAPIError, WordPressConnectionError):
            raise
        except Exception as e:
            logger.exception("Unexpected error deleting WordPress event %d", event_id)
            raise WordPressAPIError(
                f"Unexpected error: {str(e)}",
                status_code=None,
                user_message="An unexpected error occurred during deletion.",
            ) from e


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
