"""The test suite never touches the athlete's data and fails clearly, not at random (#300).

The app's default ``db_url`` is ``./mycoach.db``, resolved against the working directory
when ``mycoach.database`` builds its engines. Run from the main checkout, that file is the
athlete's real database, and ``make check`` and the Stop gate run the suite there. So the
app's own engines (the ones jobs and the lifespan use) must open a file somewhere else.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from mycoach import database

ROOT = Path(__file__).resolve().parent.parent


async def _database_file(engine: AsyncEngine) -> Path:
    async with engine.connect() as conn:
        rows = (await conn.exec_driver_sql("PRAGMA database_list")).all()
    return Path(next(row[2] for row in rows if row[1] == "main")).resolve()


@pytest.mark.parametrize("name", ["engine", "health_engine"])
async def test_the_app_engines_open_no_database_in_the_working_directory_or_the_repo(
    name: str, request: pytest.FixtureRequest
) -> None:
    db_file = await _database_file(getattr(database, name))

    started_in = Path(request.config.invocation_params.dir).resolve()
    assert not db_file.is_relative_to(started_in)
    assert not db_file.is_relative_to(ROOT)


def test_the_suite_refuses_to_start_when_the_temp_volume_is_nearly_full() -> None:
    """A full temp volume fails as one clear error, not as random setup errors.

    The test databases and ``tmp_path`` live in the temp directory. In a Claude Code sandbox
    that is a small volume shared by every session, and when other sessions fill it, tests
    error at setup at random and pass on the rerun. Asking for more free space than any
    disk has stands in for a full one.
    """
    env = {**os.environ, "MYCOACH_TEST_MIN_FREE_MB": str(10**12)}
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "--collect-only", "-q"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert "free in the temp directory" in output
    assert tempfile.gettempdir() in output


def test_a_run_that_writes_a_database_in_the_working_directory_fails(tmp_path: Path) -> None:
    """Every run checks it left ``./mycoach.db*`` alone, so a test that escapes the
    throwaway database fails the run instead of writing to the athlete's real one."""
    (tmp_path / "conftest.py").write_text((ROOT / "conftest.py").read_text())
    (tmp_path / "test_escapes.py").write_text(
        "from pathlib import Path\n\n\n"
        "def test_writes_the_default_database() -> None:\n"
        "    Path('mycoach.db').write_bytes(b'')\n"
    )
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=120,
    )

    output = result.stdout + result.stderr
    assert "1 passed" in output
    assert result.returncode != 0
    assert "mycoach.db" in output
    assert "working directory" in output
