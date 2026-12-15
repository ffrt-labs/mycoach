"""The dev-safe outbox (#302): emails written to disk instead of sent.

In dev-safe every email the app would send lands in ``settings.email_outbox_dir``
(``.outbox/`` by default, gitignored) as ``<timestamp>-<kind>.html``, so an agent can
open and inspect it. The file is the rendered HTML, preceded by a comment recording
the subject and recipient. Nothing here can reach Resend or SMTP.

``write_to_outbox`` is the one writer: the sender's dev-safe branch uses it, and so
can anything else that renders emails for inspection.
"""

from datetime import UTC, datetime
from pathlib import Path

__all__ = ["outbox_document", "write_to_outbox"]


def _comment_safe(text: str) -> str:
    """Text that can't end (or nest) the HTML comment it sits in."""
    return text.replace("--", "- -").replace("\n", " ")


def outbox_document(subject: str, html: str, *, to: str = "") -> str:
    """An outbox file's text: the HTML under a comment naming its subject and recipient."""
    return f"<!--\nSubject: {_comment_safe(subject)}\nTo: {_comment_safe(to)}\n-->\n{html}"


def write_to_outbox(
    kind: str,
    subject: str,
    html: str,
    outbox_dir: Path | str,
    *,
    to: str = "",
    sent_at: datetime | None = None,
) -> Path:
    """Write one email to the outbox and return its path.

    ``kind`` names the email (the template stem, e.g. ``daily_briefing``) and ends
    the file name. The timestamp is UTC to the microsecond, so files sort in send
    order; a second email in the same instant gets a ``-2`` suffix, never overwrites.
    """
    directory = Path(outbox_dir)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = (sent_at or datetime.now(UTC)).astimezone(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
    path = directory / f"{stamp}-{kind}.html"
    n = 2
    while path.exists():
        path = directory / f"{stamp}-{kind}-{n}.html"
        n += 1
    path.write_text(outbox_document(subject, html, to=to), encoding="utf-8")
    return path
