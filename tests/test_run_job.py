"""The synchronous job runner (#305): run a scheduler job to completion and see its result."""

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from mycoach.config import Settings
from mycoach.scheduler.scheduler import RUNNERS
from mycoach.tools import run_job, seed_dev
from tests.conftest import test_session as app_session


@pytest.fixture
def dev_safe(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """MYCOACH_ENV=dev-safe with no real credential in the environment, email left off."""
    for name in ("MYCOACH_OPENROUTER_API_KEY", "MYCOACH_LLM_PROVIDER", "CLAUDE_CODE_OAUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MYCOACH_ENV", "dev-safe")
    # The jobs import their session factory by name; point it at the test engine too.
    monkeypatch.setattr("mycoach.scheduler.jobs.async_session", app_session)
    return tmp_path


def _outbox(root: Path) -> list[str]:
    return sorted(p.name for p in (root / ".outbox").glob("*.html"))


async def test_weekly_plan_in_dev_safe_writes_its_email_to_the_outbox(dev_safe: Path) -> None:
    """MYCOACH_EMAIL_ENABLED is false (conftest.py), yet dev-safe's emails still land."""
    await seed_dev.seed()

    result = await run_job.run_job("weekly_plan")

    assert result.status == "success", result
    assert result.outbox == _outbox(dev_safe)
    assert any(name.endswith("-weekly_plan.html") for name in result.outbox)


async def test_a_deliberate_skip_reports_why_and_exits_3(dev_safe: Path) -> None:
    await seed_dev.seed()
    await run_job.run_job("weekly_plan")

    again = await run_job.run_job("weekly_plan")

    assert again.status == "skipped"
    assert again.skip_reason
    assert again.exit_code == 3
    assert again.outbox == []


async def test_a_failed_job_exits_1_and_its_alert_lands_in_the_outbox(
    dev_safe: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A Garmin login that fails is a failed sync; dev-safe still writes the alert email."""
    await seed_dev.seed()
    refused = MagicMock(auth_error="bad password")
    refused.authenticate = AsyncMock(return_value=False)
    monkeypatch.setattr("mycoach.scheduler.jobs.GarminSource", MagicMock(return_value=refused))

    result = await run_job.run_job("garmin_sync")

    assert result.status == "failed"
    assert result.exit_code == 1
    assert "bad password" in (result.error or "")
    assert [(r.job, r.status) for r in result.runs] == [
        ("garmin_auth_alert", "success"),
        ("garmin_sync", "failed"),
    ]
    assert [name.split("-", 1)[1] for name in result.outbox] == ["garmin_auth_failed.html"]


def test_every_registered_job_id_can_be_run() -> None:
    assert set(run_job.JOB_IDS) == set(RUNNERS)


def test_an_unknown_job_id_exits_2(dev_safe: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exited:
        run_job.main(["no_such_job"])

    assert exited.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_it_refuses_outside_dev_safe(capsys: pytest.CaptureFixture[str]) -> None:
    """Outside dev-safe a job would sync real Garmin and send real email."""
    assert run_job.main(["weekly_plan"]) == 4
    assert "only runs in dev-safe" in capsys.readouterr().err


def test_outside_dev_safe_email_off_still_means_no_email() -> None:
    """Dev-safe counts as email on (its backend is the outbox); nothing else changes."""
    assert Settings(email_enabled=False).emails_on is False
    assert Settings(env="dev-safe", llm_provider="fake", openrouter_api_key="").emails_on is True
