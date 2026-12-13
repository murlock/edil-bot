"""Daily wake-up of reservation threads that went quiet shortly before their event."""

import datetime
import logging
from zoneinfo import ZoneInfo

import discord

from .db import Reservation, ReservationStore
from .formatting import format_day, format_time

TIMEZONE = ZoneInfo("Europe/Paris")
WAKE_UP_TIME = datetime.time(hour=13, tzinfo=TIMEZONE)
# Wake up threads whose event takes place within this delay...
UPCOMING_WINDOW = datetime.timedelta(days=7)
# ...and that had no message for at least this long. The wake-up message counts as activity, so
# keeping this longer than UPCOMING_WINDOW is what prevents reminding the same event twice.
QUIET_PERIOD = datetime.timedelta(days=14)


def _has_started(reservation: Reservation, now: datetime.datetime) -> bool:
    if reservation.event_date is None or reservation.start_time is None:
        return False
    return datetime.datetime.combine(reservation.event_date, reservation.start_time, tzinfo=TIMEZONE) <= now


def _is_quiet(thread: discord.Thread, now: datetime.datetime) -> bool:
    # Discord IDs embed their creation time, so there is no need to fetch the message itself.
    last_activity = discord.utils.snowflake_time(thread.last_message_id or thread.id)
    return now - last_activity >= QUIET_PERIOD


def _format_message(reservation: Reservation) -> str:
    when = format_day(reservation.event_date).lower() if reservation.event_date else "bientôt"
    if reservation.start_time and reservation.end_time:
        when += f", {format_time(reservation.start_time)} - {format_time(reservation.end_time)}"
    return f"👋 L'ouverture « {reservation.event_title} » approche : {when}. Qui vient ?"


async def _wake_up_if_quiet(
    client: discord.Client, thread_id: int, reservation: Reservation, forum_id: int, now: datetime.datetime
) -> None:
    try:
        # Fetched rather than read from the cache, which does not hold archived threads.
        thread = await client.fetch_channel(thread_id)
    except discord.NotFound:
        logging.info("Thread %s no longer exists; no wake-up.", thread_id)
        return
    if not isinstance(thread, discord.Thread) or thread.parent_id != forum_id or thread.locked:
        return
    if not _is_quiet(thread, now):
        return
    # Posting also unarchives the thread. The title is free text: never let it ping anyone.
    await thread.send(_format_message(reservation), allowed_mentions=discord.AllowedMentions.none())
    logging.info("Woke up thread %s (event on %s).", thread_id, reservation.event_date)


async def wake_up_quiet_threads(
    client: discord.Client, store: ReservationStore, forum_id: int, now: datetime.datetime
) -> None:
    """Post in every thread of `forum_id` whose event is close but that nobody wrote in lately.

    Candidates come from the database, not from Discord's active threads: Discord archives
    threads after at most a week or so of inactivity, so the quiet ones are often not active.
    `now` must be timezone-aware, in TIMEZONE."""
    today = now.date()
    upcoming = await store.list_between(today, today + UPCOMING_WINDOW)
    for thread_id, reservation in upcoming.items():
        if _has_started(reservation, now):
            continue
        try:
            await _wake_up_if_quiet(client, thread_id, reservation, forum_id, now)
        except Exception:  # pylint: disable=broad-exception-caught
            logging.exception("Failed to wake up thread %s.", thread_id)
