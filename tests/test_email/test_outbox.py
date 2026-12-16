"""The dev-safe outbox (#302): every email lands in `.outbox/` instead of going out."""

import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from mycoach.config import Settings
from mycoach.email.outbox import write_to_outbox
from mycoach.email.sender import send_email, send_garmin_auth_failed, send_no_availability

REPO_ROOT = Path(__file__).resolve().parents[2]


class TestWriteToOutbox:
    def test_writes_a_timestamped_html_file_named_after_the_kind(self, tmp_path: Path) -> None:
        sent_at = datetime(2026, 12, 15, 7, 30, 5, 123456, tzinfo=UTC)

        path = write_to_outbox(
            "daily_briefing", "MyCoach — Daily Briefing", "<p>Hi</p>", tmp_path, sent_at=sent_at
        )

        assert path == tmp_path / "20261215T073005.123456Z-daily_briefing.html"
        html = path.read_text(encoding="utf-8")
        assert "<p>Hi</p>" in html
        assert "Subject: MyCoach — Daily Briefing" in html

    def test_creates_the_outbox_directory(self, tmp_path: Path) -> None:
        path = write_to_outbox("weekly_plan", "Plan", "<p>Hi</p>", tmp_path / "nested" / ".outbox")
        assert path.parent == tmp_path / "nested" / ".outbox"
        assert path.exists()

    def test_two_emails_in_the_same_instant_both_survive(self, tmp_path: Path) -> None:
        sent_at = datetime(2026, 12, 15, 7, 30, tzinfo=UTC)
        first = write_to_outbox("weekly_recap", "A", "<p>1</p>", tmp_path, sent_at=sent_at)
        second = write_to_outbox("weekly_recap", "B", "<p>2</p>", tmp_path, sent_at=sent_at)
        assert first != second
        assert "<p>1</p>" in first.read_text(encoding="utf-8")
        assert "<p>2</p>" in second.read_text(encoding="utf-8")

    def test_a_subject_cannot_close_the_comment_it_is_recorded_in(self, tmp_path: Path) -> None:
        path = write_to_outbox("post_workout", "Run --> <b>x</b>", "<p>Hi</p>", tmp_path)
        header = path.read_text(encoding="utf-8").split("<p>Hi</p>")[0]
        assert header.count("-->") == 1  # only the comment's own closer


def _dev_safe_settings(tmp_path: Path, **overrides: object) -> Settings:
    """Dev-safe settings that also carry Resend and SMTP config.

    Dev-safe refuses those credentials at boot, so ``model_construct`` skips the
    validators to prove the sender ignores them even if they somehow got through.
    """
    values: dict[str, object] = {
        "env": "dev-safe",
        "email_enabled": True,
        "email_from": "coach@example.com",
        "email_to": "user@example.com",
        "email_resend_api_key": "re_real_key",
        "email_smtp_host": "smtp.example.com",
        "email_outbox_dir": str(tmp_path / ".outbox"),
    }
    values.update(overrides)
    return Settings.model_construct(**values)  # type: ignore[arg-type]


class TestSendEmailInDevSafe:
    @patch("mycoach.email.sender.smtplib.SMTP")
    @patch("mycoach.email.sender.resend")
    def test_writes_to_the_outbox_and_never_calls_resend_or_smtp(
        self, mock_resend: MagicMock, mock_smtp: MagicMock, tmp_path: Path
    ) -> None:
        settings = _dev_safe_settings(tmp_path)

        sent = send_email(
            "user@example.com", "Subject", "<p>Hi</p>", settings, kind="daily_briefing"
        )

        assert sent is True
        mock_resend.Emails.send.assert_not_called()
        mock_smtp.assert_not_called()
        [path] = (tmp_path / ".outbox").iterdir()
        assert re.fullmatch(r"\d{8}T\d{6}\.\d{6}Z-daily_briefing\.html", path.name)
        assert "Subject: Subject" in path.read_text(encoding="utf-8")

    @patch("mycoach.email.sender.smtplib.SMTP")
    @patch("mycoach.email.sender.resend")
    def test_writes_to_the_outbox_even_with_email_disabled(
        self, mock_resend: MagicMock, mock_smtp: MagicMock, tmp_path: Path
    ) -> None:
        settings = _dev_safe_settings(tmp_path, email_enabled=False)

        assert send_email("user@example.com", "Subject", "<p>Hi</p>", settings) is True

        mock_resend.Emails.send.assert_not_called()
        mock_smtp.assert_not_called()
        assert len(list((tmp_path / ".outbox").iterdir())) == 1

    @pytest.mark.parametrize(
        ("send", "kind", "subject"),
        [
            (lambda s: send_no_availability("2026-12-14", s), "no_availability", "No Plan"),
            (lambda s: send_garmin_auth_failed("bad password", s), "garmin_auth_failed", "Garmin"),
        ],
    )
    @patch("mycoach.email.sender.smtplib.SMTP")
    @patch("mycoach.email.sender.resend")
    def test_each_email_kind_names_its_outbox_file(
        self,
        mock_resend: MagicMock,
        mock_smtp: MagicMock,
        tmp_path: Path,
        send: object,
        kind: str,
        subject: str,
    ) -> None:
        settings = _dev_safe_settings(tmp_path)

        assert send(settings) is True  # type: ignore[operator]

        [path] = (tmp_path / ".outbox").iterdir()
        assert path.name.endswith(f"-{kind}.html")
        assert subject in path.read_text(encoding="utf-8")
        mock_resend.Emails.send.assert_not_called()
        mock_smtp.assert_not_called()


class TestDevSafeBoot:
    def test_email_enabled_boots_without_a_real_backend(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.chdir(tmp_path)
        for name in ("MYCOACH_OPENROUTER_API_KEY", "MYCOACH_LLM_PROVIDER"):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv("MYCOACH_ENV", "dev-safe")
        monkeypatch.setenv("MYCOACH_EMAIL_ENABLED", "true")

        settings = Settings()

        assert settings.email_enabled
        assert settings.email_outbox_dir == ".outbox"

    def test_email_enabled_outside_dev_safe_still_needs_a_backend(self) -> None:
        with pytest.raises(ValueError, match="no email backend is configured"):
            Settings(  # type: ignore[call-arg]
                _env_file=None, env="test", email_enabled=True, email_to="user@example.com"
            )


def test_the_outbox_is_gitignored() -> None:
    result = subprocess.run(
        ["git", "check-ignore", "-q", ".outbox/20261215T073005.123456Z-daily_briefing.html"],
        cwd=REPO_ROOT,
        check=False,
    )
    assert result.returncode == 0
