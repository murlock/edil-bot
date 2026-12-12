"""Run scripts/backup_db.sh against a throwaway MySQL compose project (needs Docker)."""

import gzip
import os
import stat
import subprocess
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "scripts" / "backup_db.sh"
DAY_SECONDS = 24 * 60 * 60

COMPOSE_YAML = """
services:
  mysql:
    image: mysql:8.4
    environment:
      MYSQL_DATABASE: edil_bot
      MYSQL_USER: edil_bot
      MYSQL_PASSWORD: test
      MYSQL_ROOT_PASSWORD: root-test
    tmpfs:
      - /var/lib/mysql
    healthcheck:
      # Over TCP: the temporary server used during first-boot initialisation only listens on the socket.
      test: ["CMD-SHELL", "mysqladmin ping -h 127.0.0.1 -u root -p\\"$$MYSQL_ROOT_PASSWORD\\""]
      interval: 2s
      timeout: 5s
      retries: 90
"""

# Same command as the import section of MYSQL.md.
MYSQL_CLIENT = 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -u root "$MYSQL_DATABASE"'


@dataclass(frozen=True)
class ComposeProject:
    file: Path
    name: str

    def run(self, *args: str, stdin: bytes = b"") -> bytes:
        command = ["docker", "compose", "-p", self.name, "-f", str(self.file), *args]
        return subprocess.run(command, input=stdin, capture_output=True, check=True).stdout

    def sql(self, statements: bytes) -> str:
        return self.run("exec", "-T", "mysql", "sh", "-c", MYSQL_CLIENT, stdin=statements).decode()

    def backup(self, backup_dir: Path, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(SCRIPT)],
            env={
                **os.environ,
                "COMPOSE_PROJECT_NAME": self.name,
                "BACKUP_COMPOSE_FILE": str(self.file),
                "BACKUP_DIR": str(backup_dir),
                **env,
            },
            capture_output=True,
            text=True,
            check=False,
        )


def _write_project(directory: Path) -> ComposeProject:
    compose_file = directory / "docker-compose.yml"
    compose_file.write_text(COMPOSE_YAML)
    return ComposeProject(file=compose_file, name=f"edil-bot-test-{uuid.uuid4().hex[:12]}")


@pytest.fixture(name="running", scope="module")
def running_fixture(tmp_path_factory: pytest.TempPathFactory) -> Iterator[ComposeProject]:
    project = _write_project(tmp_path_factory.mktemp("compose"))
    try:
        project.run("up", "-d", "--wait")
        yield project
    finally:
        project.run("down", "-v")


@pytest.fixture(name="stopped")
def stopped_fixture(tmp_path: Path) -> ComposeProject:
    return _write_project(tmp_path)


def _old_backup(backup_dir: Path, name: str, age_days: int) -> Path:
    backup_dir.mkdir(exist_ok=True)
    path = backup_dir / name
    path.write_bytes(b"old")
    modified = time.time() - age_days * DAY_SECONDS
    os.utime(path, (modified, modified))
    return path


def test_backup_can_be_imported_back(running: ComposeProject, tmp_path: Path) -> None:
    running.sql("CREATE TABLE openings (title TEXT); INSERT INTO openings VALUES ('Soirée 🎲');".encode())

    result = running.backup(tmp_path / "backups")
    assert result.returncode == 0, result.stderr
    running.sql(b"DELETE FROM openings; INSERT INTO openings VALUES ('added after backup');")
    (backup,) = (tmp_path / "backups").iterdir()
    running.sql(gzip.decompress(backup.read_bytes()))

    assert running.sql(b"SELECT title FROM openings;").splitlines() == ["title", "Soirée 🎲"]


def test_backup_is_readable_only_by_its_owner(running: ComposeProject, tmp_path: Path) -> None:
    result = running.backup(tmp_path / "backups")

    assert result.returncode == 0, result.stderr
    (backup,) = (tmp_path / "backups").iterdir()
    assert stat.S_IMODE(backup.stat().st_mode) == 0o600


def test_success_deletes_only_expired_backups(running: ComposeProject, tmp_path: Path) -> None:
    expired = _old_backup(tmp_path / "backups", "edil_bot-2020-01-01_030000.sql.gz", age_days=8)
    recent = _old_backup(tmp_path / "backups", "edil_bot-2020-01-02_030000.sql.gz", age_days=6)
    unrelated = _old_backup(tmp_path / "backups", "keep-me.sql.gz", age_days=100)

    result = running.backup(tmp_path / "backups", BACKUP_RETENTION_DAYS="7")

    assert result.returncode == 0, result.stderr
    assert not expired.exists()
    assert recent.exists()
    assert unrelated.exists()


def test_failed_dump_reports_error_and_keeps_old_backups(stopped: ComposeProject, tmp_path: Path) -> None:
    expired = _old_backup(tmp_path / "backups", "edil_bot-2020-01-01_030000.sql.gz", age_days=100)

    result = stopped.backup(tmp_path / "backups")

    assert result.returncode != 0
    assert "Backup failed" in result.stderr
    assert list((tmp_path / "backups").iterdir()) == [expired]


@pytest.mark.parametrize("retention", ["0", "-1", "two weeks", ""])
def test_invalid_retention_is_rejected(stopped: ComposeProject, tmp_path: Path, retention: str) -> None:
    result = stopped.backup(tmp_path / "backups", BACKUP_RETENTION_DAYS=retention)

    assert result.returncode != 0
    assert "BACKUP_RETENTION_DAYS" in result.stderr
