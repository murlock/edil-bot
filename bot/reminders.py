"""Wake-up of reservation threads one week and one day before their event."""

import datetime
import logging
from collections.abc import Callable
from zoneinfo import ZoneInfo

import discord

from .db import Reservation, ReservationStore
from .formatting import format_day, format_time

TIMEZONE = ZoneInfo("Europe/Paris")
WAKE_UP_TIME = datetime.time(hour=13, tzinfo=TIMEZONE)
# The job runs once a day and only looks at the events exactly this far ahead, so each event
# gets one reminder per delay.
WEEK_BEFORE = datetime.timedelta(days=7)
DAY_BEFORE = datetime.timedelta(days=1)


def _format_when(reservation: Reservation) -> str:
    when = format_day(reservation.event_date).lower() if reservation.event_date else "bientôt"
    if reservation.start_time and reservation.end_time:
        when += f", {format_time(reservation.start_time)} - {format_time(reservation.end_time)}"
    return when


def _format_week_message(reservation: Reservation) -> str:
    return f"👋 L'ouverture « {reservation.event_title} » approche : {_format_when(reservation)}. Qui vient ?"


def _format_day_message(reservation: Reservation) -> str:
    return (
        f"👋 C'est demain ! L'ouverture « {reservation.event_title} » a lieu {_format_when(reservation)}. "
        "Qui vient ?"
    )


REMINDERS: dict[datetime.timedelta, Callable[[Reservation], str]] = {
    WEEK_BEFORE: _format_week_message,
    DAY_BEFORE: _format_day_message,
}


async def _wake_up(client: discord.Client, thread_id: int, message: str, forum_id: int) -> None:
    try:
        # Fetched rather than read from the cache, which does not hold archived threads.
        thread = await client.fetch_channel(thread_id)
    except discord.NotFound:
        logging.info("Thread %s no longer exists; no wake-up.", thread_id)
        return
    if not isinstance(thread, discord.Thread) or thread.parent_id != forum_id or thread.locked:
        return
    # Posting also unarchives the thread. The title is free text: never let it ping anyone.
    await thread.send(message, allowed_mentions=discord.AllowedMentions.none())
    logging.info("Woke up thread %s.", thread_id)


async def wake_up_upcoming_threads(
    client: discord.Client, store: ReservationStore, forum_id: int, now: datetime.datetime
) -> None:
    """Post in every thread of `forum_id` whose event takes place in exactly one of the REMINDERS delays.

    Candidates come from the database, not from Discord's active threads: Discord archives
    threads after at most a week or so of inactivity, so the ones to wake up are often not active.
    `now` must be timezone-aware, in TIMEZONE."""
    for delay, format_message in REMINDERS.items():
        event_date = now.date() + delay
        upcoming = await store.list_between(event_date, event_date)
        for thread_id, reservation in upcoming.items():
            try:
                await _wake_up(client, thread_id, format_message(reservation), forum_id)
            except Exception:  # pylint: disable=broad-exception-caught
                logging.exception("Failed to wake up thread %s (event on %s).", thread_id, event_date)
