"""Detection of events announced on, or close to, an already taken time slot."""

import datetime

from .db import Reservation, ReservationStore
from .formatting import format_day, format_time

DISCORD_MESSAGE_LIMIT = 2000
MAX_TITLE_LENGTH = 100
MAX_COMMENT_LENGTH = 150
# Room kept for the "… et N autre(s)" line when there are too many events to list.
MORE_LINE_LENGTH = 50
# Events closer than this also conflict: an event ending at 17h is reported to one starting at
# 17h, 17h30 or 18h, so that the organisers can agree on who welcomes the players.
MARGIN = datetime.timedelta(hours=1)


def _is_close(reservation: Reservation, date: datetime.date, start: datetime.time, end: datetime.time) -> bool:
    if reservation.start_time is None or reservation.end_time is None:
        return False
    # time has no arithmetic: compare datetimes of the same day.
    other_start = datetime.datetime.combine(date, reservation.start_time)
    other_end = datetime.datetime.combine(date, reservation.end_time)
    new_start = datetime.datetime.combine(date, start)
    new_end = datetime.datetime.combine(date, end)
    return other_start <= new_end + MARGIN and new_start <= other_end + MARGIN


async def find_overlaps(
    store: ReservationStore,
    date: datetime.date,
    start: datetime.time,
    end: datetime.time,
    exclude_thread_id: int | None = None,
) -> dict[int, Reservation]:
    """Return {thread_id: reservation} for the events of `date` overlapping `start`-`end`, or less
    than MARGIN before or after it.

    Only the same day is checked, even near midnight. Old reservations saved without times cannot be compared
    and are ignored. `exclude_thread_id` is the event being edited, which cannot conflict with itself."""
    same_day = await store.list_between(date, date)
    return {
        thread_id: reservation
        for thread_id, reservation in same_day.items()
        if thread_id != exclude_thread_id and _is_close(reservation, date, start, end)
    }


def _shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _format_event(thread_id: int, reservation: Reservation, guild_id: int | None) -> str:
    lines = [f"**[{reservation.event_type}] {_shorten(reservation.event_title, MAX_TITLE_LENGTH)}**"]
    if reservation.event_date and reservation.start_time and reservation.end_time:
        lines.append(
            f"{format_day(reservation.event_date)}, {format_time(reservation.start_time)} - "
            f"{format_time(reservation.end_time)}, par <@{reservation.author_id}>"
        )
    if reservation.comment:
        lines.append(f"Commentaire : {_shorten(reservation.comment, MAX_COMMENT_LENGTH)}")
    # A full URL, not a <#id> mention: it also works for archived threads the client has not loaded.
    lines.append(f"👉 [Voir le thread](https://discord.com/channels/{guild_id}/{thread_id})")
    return "\n".join(lines)


def format_overlap_message(overlaps: dict[int, Reservation], guild_id: int | None) -> str:
    """Warning listing the existing events and asking to contact their organisers first."""
    header = "⚠️ Il y a déjà un évènement sur ce créneau, ou à moins d'une heure :"
    footer = "Contactez d'abord l'organisateur dans le thread pour vous coordonner."
    if len(overlaps) == 1:
        (reservation,) = overlaps.values()
        footer = f"Contactez d'abord <@{reservation.author_id}> dans ce thread pour vous coordonner."

    parts = [header]
    for index, (thread_id, reservation) in enumerate(overlaps.items()):
        event = _format_event(thread_id, reservation, guild_id)
        if len("\n\n".join([*parts, event, footer])) > DISCORD_MESSAGE_LIMIT - MORE_LINE_LENGTH:
            parts.append(f"… et {len(overlaps) - index} autre(s) évènement(s).")
            break
        parts.append(event)
    return "\n\n".join([*parts, footer])
