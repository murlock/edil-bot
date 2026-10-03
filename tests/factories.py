from bot.main import ReservationModal


def make_reservation_modal(date: str, start: str = "10:00", end: str = "12:00") -> ReservationModal:
    return ReservationModal(
        author="tester",
        author_id=1,
        event_type="Jeu Libre",
        name="Test Event",
        date=date,
        start=start,
        end=end,
        comment="",
    )
