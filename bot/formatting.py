import datetime

FRENCH_WEEKDAYS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
FRENCH_MONTHS = [
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
]


def format_day(date: datetime.date) -> str:
    """French day without the year, e.g. "Samedi 19 décembre"."""
    return f"{FRENCH_WEEKDAYS[date.weekday()]} {date.day} {FRENCH_MONTHS[date.month - 1]}"


def format_time(time: datetime.time) -> str:
    if time.minute == 0:
        return f"{time.hour}h"
    return f"{time.hour}h{time.minute:02d}"
