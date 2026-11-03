import os
from collections.abc import Iterator

import pytest
from testcontainers.community.mysql import MySqlContainer

from tests.mysql_settings import MySQLSettings

# bot.main reads DISCORD_TOKEN at import time, so it must be set before any test module imports it.
os.environ.setdefault("DISCORD_TOKEN", "test-token")

MYSQL_USER = "edil_bot"
MYSQL_PASSWORD = "test"
MYSQL_DATABASE = "edil_bot_test"


@pytest.fixture(autouse=True)
def allowed_role(monkeypatch: pytest.MonkeyPatch) -> None:
    """Configure the permanent role for every test (the real value comes from ROLE_ALLOWED_ID)."""
    # Imported here, not at module level: bot.main needs DISCORD_TOKEN set (above) before import.
    from bot import main  # pylint: disable=import-outside-toplevel
    from tests.factories import \
        TEST_ROLE_ID  # pylint: disable=import-outside-toplevel

    monkeypatch.setattr(main, "ROLE_ALLOWED_ID", TEST_ROLE_ID)


@pytest.fixture(scope="session")
def mysql_settings() -> Iterator[MySQLSettings]:
    """Start a throwaway MySQL server in Docker for the whole test session."""
    container = MySqlContainer("mysql:8.4", username=MYSQL_USER, password=MYSQL_PASSWORD, dbname=MYSQL_DATABASE)
    # Keep the data dir in RAM: first-boot initialisation on disk can exceed the 120s readiness timeout.
    container.with_tmpfs_mount("/var/lib/mysql")
    container.start()
    try:
        yield MySQLSettings(
            host=container.get_container_host_ip(),
            port=int(container.get_exposed_port(3306)),
            user=MYSQL_USER,
            password=MYSQL_PASSWORD,
            database=MYSQL_DATABASE,
        )
    finally:
        container.stop()
