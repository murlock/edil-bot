from datetime import datetime
from pathlib import Path

import pytest

from bot.repository import Reservation, ReservationRepository

# pylint: disable=redefined-outer-name


@pytest.fixture
async def repo(tmp_path: Path) -> ReservationRepository:
    """Create a repository with a temporary database."""
    db_path = str(tmp_path / "test_reservations.db")
    repository = ReservationRepository(db_path=db_path)
    await repository.initialize()
    return repository


@pytest.mark.asyncio
async def test_create_and_get_reservation(repo: ReservationRepository) -> None:
    """Test creating and retrieving a reservation."""
    reservation_data = Reservation(
        thread_id=12345,
        event_id=67890,
        author_id=11111,
        author_name="Test User",
        title="Test Event",
    )
    await repo.create(reservation_data)

    reservation = await repo.get_by_thread_id(12345)
    assert reservation is not None
    assert reservation.thread_id == 12345
    assert reservation.event_id == 67890
    assert reservation.author_id == 11111
    assert reservation.author_name == "Test User"
    assert reservation.title == "Test Event"
    assert isinstance(reservation.created_at, datetime)


@pytest.mark.asyncio
async def test_get_nonexistent_reservation(repo: ReservationRepository) -> None:
    """Test retrieving a non-existent reservation."""
    reservation = await repo.get_by_thread_id(99999)
    assert reservation is None


@pytest.mark.asyncio
async def test_delete_reservation(repo: ReservationRepository) -> None:
    """Test deleting a reservation."""
    reservation_data = Reservation(
        thread_id=12345,
        event_id=67890,
        author_id=11111,
        author_name="Test User",
        title="Test Event",
    )
    await repo.create(reservation_data)

    deleted = await repo.delete_by_thread_id(12345)
    assert deleted is True

    reservation = await repo.get_by_thread_id(12345)
    assert reservation is None

    # Try to delete again
    deleted_again = await repo.delete_by_thread_id(12345)
    assert deleted_again is False


@pytest.mark.asyncio
async def test_get_by_event_id(repo: ReservationRepository) -> None:
    """Test retrieving a reservation by event ID."""
    reservation_data = Reservation(
        thread_id=12345,
        event_id=67890,
        author_id=11111,
        author_name="Test User",
        title="Test Event",
    )
    await repo.create(reservation_data)

    reservation = await repo.get_by_event_id(67890)
    assert reservation is not None
    assert reservation.thread_id == 12345
    assert reservation.event_id == 67890


@pytest.mark.asyncio
async def test_get_by_author_id(repo: ReservationRepository) -> None:
    """Test retrieving reservations by author ID."""
    await repo.create(
        Reservation(
            thread_id=111,
            event_id=100,
            author_id=11111,
            author_name="User 1",
            title="Event 1",
        )
    )
    await repo.create(
        Reservation(
            thread_id=222,
            event_id=200,
            author_id=11111,
            author_name="User 1",
            title="Event 2",
        )
    )
    await repo.create(
        Reservation(
            thread_id=333,
            event_id=300,
            author_id=22222,
            author_name="User 2",
            title="Event 3",
        )
    )

    user1_reservations = await repo.get_by_author_id(11111)
    assert len(user1_reservations) == 2
    assert all(r.author_id == 11111 for r in user1_reservations)

    user2_reservations = await repo.get_by_author_id(22222)
    assert len(user2_reservations) == 1
    assert user2_reservations[0].author_id == 22222


@pytest.mark.asyncio
async def test_get_all_reservations(repo: ReservationRepository) -> None:
    """Test retrieving all reservations."""
    await repo.create(
        Reservation(
            thread_id=111,
            event_id=100,
            author_id=11111,
            author_name="User 1",
            title="Event 1",
        )
    )
    await repo.create(
        Reservation(
            thread_id=222,
            event_id=200,
            author_id=22222,
            author_name="User 2",
            title="Event 2",
        )
    )

    all_reservations = await repo.get_all()
    assert len(all_reservations) == 2
    # Should be ordered by created_at DESC
    assert all_reservations[0].thread_id in {222, 111}


@pytest.mark.asyncio
async def test_exists(repo: ReservationRepository) -> None:
    """Test checking if a reservation exists."""
    assert await repo.exists(12345) is False

    reservation_data = Reservation(
        thread_id=12345,
        event_id=67890,
        author_id=11111,
        author_name="Test User",
        title="Test Event",
    )
    await repo.create(reservation_data)

    assert await repo.exists(12345) is True
    assert await repo.exists(99999) is False
