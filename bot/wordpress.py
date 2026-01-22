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
        max_retries: int = 3,
        retry_delay: float = 1.0,
        read_body: bool = True,
        **kwargs: Any,
    ) -> tuple[int, dict[str, Any], str, dict[str, str]]:
        """Make an HTTP request with retry logic and exponential backoff.

        Returns:
            tuple: (status_code, response_data (dict or None), response_text, headers)
        """
        last_exception: Exception | None = None

        for attempt in range(max_retries):
            try:
                traces = self._get_trace_config()
                timeout = aiohttp.ClientTimeout(total=30)  # 30 second timeout
                async with aiohttp.ClientSession(trace_configs=traces, timeout=timeout) as session:
                    async with session.request(method, url, **kwargs) as response:
                        # Log status immediately
                        logger.debug(
                            "HTTP %s %s -> Status: %d (attempt %d/%d)",
                            method,
                            url,
                            response.status,
                            attempt + 1,
                            max_retries,
                        )

                        # Read headers first (available even if body connection closes)
                        headers = dict(response.headers)

                        # Read response body while still in context
                        response_data: dict[str, Any] | None = None
                        response_text = ""

                        if read_body:
                            try:
                                # Read as text first
                                response_text = await response.text()
                                if response_text:
                                    # Try to parse as JSON from the text we read
                                    import json  # noqa: PLC0415

                                    try:
                                        response_data = json.loads(response_text)
                                    except json.JSONDecodeError:
                                        # Not valid JSON, that's okay - we have the text
                                        response_data = None
                            except Exception as read_error:
                                logger.warning(
                                    "Could not read response body: %s (type: %s)",
                                    read_error,
                                    type(read_error).__name__,
                                )
                                response_text = ""

                        # Don't retry on client errors (4xx) except 429 (rate limit)
                        if response.status < 500 or response.status == 429:
                            return (response.status, response_data or {}, response_text, headers)

                        # Retry on server errors (5xx) and rate limits (429)
                        last_exception = WordPressAPIError(
                            f"WordPress API returned {response.status}",
                            status_code=response.status,
                        )
                        logger.warning(
                            "WordPress API error %d on attempt %d/%d for %s %s",
                            response.status,
                            attempt + 1,
                            max_retries,
                            method,
                            url,
                        )

            except aiohttp.ClientConnectionError as e:
                last_exception = WordPressConnectionError(
                    f"Connection error: {str(e)}",
                    user_message="WordPress connection error. Please try again.",
                )
                logger.warning(
                    "Connection error (connection closed) on attempt %d/%d for %s %s: %s (type: %s)",
                    attempt + 1,
                    max_retries,
                    method,
                    url,
                    e,
                    type(e).__name__,
                )
            except aiohttp.ClientError as e:
                last_exception = WordPressConnectionError(
                    f"Client error: {str(e)}",
                    user_message="WordPress connection error. Please try again.",
                )
                logger.warning(
                    "Client error on attempt %d/%d for %s %s: %s (type: %s)",
                    attempt + 1,
                    max_retries,
                    method,
                    url,
                    e,
                    type(e).__name__,
                )
            except asyncio.TimeoutError as e:
                last_exception = WordPressConnectionError(
                    f"Request timeout: {str(e)}",
                    user_message="Request timed out. Please try again.",
                )
                logger.warning(
                    "Timeout on attempt %d/%d for %s %s",
                    attempt + 1,
                    max_retries,
                    method,
                    url,
                )

            # Wait before retrying (exponential backoff)
            if attempt < max_retries - 1:
                wait_time = retry_delay * (2**attempt)
                logger.info("Retrying in %.1f seconds...", wait_time)
                await asyncio.sleep(wait_time)

        # All retries failed
        if last_exception:
            raise last_exception
        raise WordPressAPIError("Failed to make request after retries")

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
            status_code, response_data, response_text, headers = await self._make_request_with_retry(
                "POST", url, json=data, auth=self.auth, read_body=True
            )

            # Log response status
            logger.info("WordPress API response status: %d for POST %s", status_code, url)

            if status_code == 201:
                # Get Location header
                location = headers.get("Location", "")
                logger.debug("Response Location header: %s", location or "(not present)")

                # Try to get event ID from response data
                if response_data:
                    event_id_raw = response_data.get("id")
                    if event_id_raw and isinstance(event_id_raw, int):
                        event_id = int(event_id_raw)
                        event_url = response_data.get("url", location) or location
                        logger.info("Successfully created WordPress event: %s", event_id)
                        return EventCalendar(id=event_id, url=event_url)

                # Fall back to Location header if response data doesn't have ID
                if location:
                    try:
                        event_id = int(location.rstrip("/").split("/")[-1])
                        logger.info("Using event ID %d from Location header", event_id)
                        return EventCalendar(id=event_id, url=location)
                    except (ValueError, IndexError):
                        logger.warning("Could not extract event ID from Location: %s", location)

                # If we have response text but couldn't parse it, log it
                if response_text:
                    logger.warning("Response text (could not parse as JSON): %s", response_text[:200])

                # Event was created but we can't get the ID
                logger.warning("Event created (201) but response missing event ID")
                raise WordPressAPIError(
                    "Event created but response missing event ID",
                    status_code=201,
                    user_message="Event was created but we couldn't retrieve its ID. Please check WordPress.",
                )

            # Handle different error status codes
            error_body = response_text[:200] if response_text else "(empty body)"
            logger.error(
                "Failed to create WordPress event. Status: %d, Response: %s",
                status_code,
                error_body,
            )

            if status_code == 401:
                raise WordPressAPIError(
                    "Authentication failed",
                    status_code=401,
                    user_message="WordPress authentication error. Please contact an administrator.",
                )
            if status_code == 403:
                raise WordPressAPIError(
                    "Permission denied",
                    status_code=403,
                    user_message="Insufficient permissions to create an event.",
                )
            if status_code == 404:
                raise WordPressAPIError(
                    "API endpoint not found",
                    status_code=404,
                    user_message="WordPress API is not available. Please contact an administrator.",
                )
            if status_code == 429:
                raise WordPressAPIError(
                    "Rate limit exceeded",
                    status_code=429,
                    user_message="Too many requests. Please wait a few moments.",
                )

            raise WordPressAPIError(
                f"Failed to create event: HTTP {status_code}",
                status_code=status_code,
                user_message="Erreur lors de la création de l'événement WordPress.",
            )

        except (WordPressAPIError, WordPressConnectionError):
            raise
        except aiohttp.ClientConnectionError as e:
            logger.error(
                "Connection error creating WordPress event. URL: %s, Error: %s",
                url,
                str(e),
            )
            raise WordPressConnectionError(
                f"Connection closed: {str(e)}",
                user_message="Unable to connect to WordPress. Please try again in a few moments.",
            ) from e
        except Exception as e:
            logger.exception(
                "Unexpected error creating WordPress event. URL: %s, Error type: %s, Error: %s",
                url,
                type(e).__name__,
                str(e),
            )
            # Try to extract status code if available
            status_code = None
            if hasattr(e, "status"):
                status_code = e.status
            elif hasattr(e, "status_code"):
                status_code = e.status_code

            error_msg = f"Unexpected error: {str(e)}"
            if status_code:
                error_msg += f" (Status: {status_code})"
                logger.error("Error had status code: %d", status_code)

            raise WordPressAPIError(
                error_msg,
                status_code=status_code,
                user_message="An unexpected error occurred. Please contact an administrator.",
            ) from e

    async def delete_calendar_event(self, event_id: int) -> None:
        """Delete a calendar event in WordPress with retry logic."""
        url = f"{self.base_url}/tribe/events/v1/events/{event_id}"

        try:
            status_code, _response_data, response_text, _headers = await self._make_request_with_retry(
                "DELETE", url, auth=self.auth, read_body=True
            )

            if status_code == 200:
                logger.info("Successfully deleted WordPress event: %d", event_id)
                return

            error_body = response_text[:200] if response_text else "(empty body)"
            logger.error(
                "Failed to delete WordPress event %d. Status: %d, Response: %s",
                event_id,
                status_code,
                error_body,
            )

            if status_code == 404:
                logger.warning("Event %d not found in WordPress (may have been already deleted)", event_id)
                return  # Event doesn't exist, consider it deleted

            if status_code == 401:
                raise WordPressAPIError(
                    "Authentication failed",
                    status_code=401,
                    user_message="WordPress authentication error.",
                )
            if status_code == 403:
                raise WordPressAPIError(
                    "Permission denied",
                    status_code=403,
                    user_message="Insufficient permissions to delete the event.",
                )

            raise WordPressAPIError(
                f"Failed to delete event: HTTP {status_code}",
                status_code=status_code,
                user_message="Error deleting WordPress event.",
            )

        except (WordPressAPIError, WordPressConnectionError):
            raise
        except Exception as e:
            logger.exception("Unexpected error deleting WordPress event %d", event_id)
            raise WordPressAPIError(
                f"Unexpected error: {str(e)}",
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
