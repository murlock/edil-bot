import base64
from collections.abc import Awaitable, Callable

from aiohttp import web
from aiohttp.test_utils import TestServer

from bot.wordpress import Wordpress


def _expected_header(username: str, password: str) -> str:
    return "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()


async def test_delete_sends_basic_auth_header(
    aiohttp_server: Callable[[web.Application], Awaitable[TestServer]],
) -> None:
    received: list[str | None] = []

    async def delete_event(request: web.Request) -> web.Response:
        received.append(request.headers.get("Authorization"))
        return web.json_response({"id": int(request.match_info["event_id"])})

    app = web.Application()
    app.router.add_delete("/wp-json/tribe/events/v1/events/{event_id}", delete_event)
    server = await aiohttp_server(app)

    wordpress = Wordpress(url=str(server.make_url("")).rstrip("/"), username="bot", app_password="ab cd é")
    await wordpress.delete_calendar_event(42)

    assert received == [_expected_header("bot", "ab cd é")]
