"""Hermetic settings for the test suite (#299, #300).

pytest loads this before ``tests/conftest.py``, so it runs before anything imports
``mycoach.database`` (which builds ``Settings`` and its engines at import time). The suite
then needs no ``.env`` (CI has none) and never reads a local one: that file holds real
credentials and may name a provider that no longer exists. Tests that want other values
pass them to ``Settings`` themselves or set them with ``monkeypatch``.

The app's own engines get a throwaway SQLite file, whatever the shell says. The default
``./mycoach.db`` is relative to the working directory, and in the main checkout that is the
athlete's real database (#300).
"""

import atexit
import os
import shutil
import tempfile
from pathlib import Path

import pytest

from mycoach.config import Settings

Settings.model_config["env_file"] = None
os.environ["MYCOACH_LLM_PROVIDER"] = "openrouter"
os.environ["MYCOACH_OPENROUTER_API_KEY"] = "sk-or-test-not-a-real-key"
os.environ["MYCOACH_EMAIL_ENABLED"] = "false"

_APP_DB_DIR = Path(tempfile.mkdtemp(prefix="mycoach-app-db-"))
atexit.register(shutil.rmtree, _APP_DB_DIR, ignore_errors=True)
os.environ["MYCOACH_DB_URL"] = f"sqlite+aiosqlite:///{_APP_DB_DIR / 'app.db'}"
for _login in ("HEALTH_DB_URL", "HEALTH_OWNER_DB_URL", "COACHING_OWNER_DB_URL"):
    os.environ.pop(f"MYCOACH_{_login}", None)

# The test databases and ``tmp_path`` live in the temp directory. Under Claude Code that is
# a small volume shared by every session. When it fills up, tests error at setup at random
# and pass on the rerun (#300), so refuse to start instead. A full run writes about 30 MB.
MIN_FREE_MB = int(os.environ.get("MYCOACH_TEST_MIN_FREE_MB", "200"))


def pytest_configure(config: pytest.Config) -> None:
    temp_dir = tempfile.gettempdir()
    free_mb = shutil.disk_usage(temp_dir).free // 2**20
    if free_mb < MIN_FREE_MB:
        pytest.exit(
            f"Only {free_mb} MB free in the temp directory {temp_dir} (need {MIN_FREE_MB} MB). "
            "Tests would error at random. Free some space, or point TMPDIR at a bigger disk.",
            returncode=pytest.ExitCode.USAGE_ERROR,
        )


# The proof: a run that creates or changes ``mycoach.db*`` where it started, or in the repo,
# fails, so a test that escapes the throwaway database can't go unnoticed (#300). Only
# file metadata is read, never the files themselves.
_APP_DB_GLOB = "mycoach.db*"
_db_files_at_start: dict[Path, tuple[int, int]] = {}


def _app_db_files(config: pytest.Config) -> dict[Path, tuple[int, int]]:
    dirs = {Path(config.invocation_params.dir).resolve(), Path(__file__).resolve().parent}
    files = {}
    for directory in dirs:
        for path in directory.glob(_APP_DB_GLOB):
            stat = path.stat()
            files[path] = (stat.st_mtime_ns, stat.st_size)
    return files


def pytest_sessionstart(session: pytest.Session) -> None:
    _db_files_at_start.update(_app_db_files(session.config))


def _touched_app_db_files(config: pytest.Config) -> list[str]:
    now = _app_db_files(config)
    return sorted(str(path) for path, meta in now.items() if _db_files_at_start.get(path) != meta)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if _touched_app_db_files(session.config):
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(
    terminalreporter: pytest.TerminalReporter, config: pytest.Config
) -> None:
    touched = _touched_app_db_files(config)
    if touched:
        terminalreporter.write_sep("=", "app database touched", red=True, bold=True)
        terminalreporter.write_line(
            "The run created or changed the app's database in the working directory or the "
            f"repo: {', '.join(touched)}. Tests must use the throwaway database (conftest.py)."
        )
