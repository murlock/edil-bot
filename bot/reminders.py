"""Wake-up of reservation threads one week before their event."""

import datetime
import logging
from zoneinfo import ZoneInfo

import discord

from .db import Reservation, ReservationStore
from .formatting import format_day, format_time

TIMEZONE = ZoneInfo("Europe/Paris")
WAKE_UP_TIME = datetime.time(hour=13, tzinfo=TIMEZONE)
# The job runs once a day and only looks at the events exactly this far ahead, so each event
# is announced once.
REMINDER_DELAY = datetime.timedelta(days=7)


def _format_message(reservation: Reservation) -> str:
    when = format_day(reservation.event_date).lower() if reservation.event_date else "bientôt"
    if reservation.start_time and reservation.end_time:
        when += f", {format_time(reservation.start_time)} - {format_time(reservation.end_time)}"
    return f"👋 L'ouverture « {reservation.event_title} » approche : {when}. Qui vient ?"


async def _wake_up(client: discord.Client, thread_id: int, reservation: Reservation, forum_id: int) -> None:
    try:
        # Fetched rather than read from the cache, which does not hold archived threads.
        thread = await client.fetch_channel(thread_id)
    except discord.NotFound:
        logging.info("Thread %s no longer exists; no wake-up.", thread_id)
        return
    if not isinstance(thread, discord.Thread) or thread.parent_id != forum_id or thread.locked:
        return
    # Posting also unarchives the thread. The title is free text: never let it ping anyone.
    await thread.send(_format_message(reservation), allowed_mentions=discord.AllowedMentions.none())
    logging.info("Woke up thread %s (event on %s).", thread_id, reservation.event_date)


async def wake_up_upcoming_threads(
    client: discord.Client, store: ReservationStore, forum_id: int, now: datetime.datetime
) -> None:
    """Post in every thread of `forum_id` whose event takes place in exactly REMINDER_DELAY.

    Candidates come from the database, not from Discord's active threads: Discord archives
    threads after at most a week or so of inactivity, so the ones to wake up are often not active.
    `now` must be timezone-aware, in TIMEZONE."""
    event_date = now.date() + REMINDER_DELAY
    upcoming = await store.list_between(event_date, event_date)
    for thread_id, reservation in upcoming.items():
        try:
            await _wake_up(client, thread_id, reservation, forum_id)
        except Exception:  # pylint: disable=broad-exception-caught
            logging.exception("Failed to wake up thread %s.", thread_id)
