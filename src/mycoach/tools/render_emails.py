"""Render every email kind and state from its fixture into the outbox (#307).

    python -m mycoach.tools.render_emails [--out DIR]

Writes ``<kind>--<state>.html`` (``weekly_recap--nothing_logged.html``) for each of
``mycoach.email.fixtures.FIXTURES`` into ``DIR`` (default ``.outbox/``), in the
outbox's format: the HTML under a comment naming its subject and recipient, plus the
component gallery (#308, ``mycoach.email.gallery``) as ``gallery.html``. A rerun
overwrites the same files with the same bytes. Nothing is sent and nothing is read
from ``.env``, the database or the network.
"""

import argparse
import os
import sys
from pathlib import Path

DEFAULT_OUT = Path(".outbox")


def render_all(out: Path) -> list[Path]:
    """Write every fixture's email into ``out``, in fixture order, then the gallery;
    return the paths."""
    from mycoach.email.fixtures import FIXTURES
    from mycoach.email.gallery import render_gallery
    from mycoach.email.outbox import outbox_document

    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for f in FIXTURES:
        email = f.render()
        path = out / f"{f.name}.html"
        path.write_bytes(
            outbox_document(email.subject, email.html, to=email.settings.email_to).encode()
        )
        paths.append(path)
    gallery = out / "gallery.html"
    gallery.write_bytes(render_gallery().encode())
    paths.append(gallery)
    return paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m mycoach.tools.render_emails")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="default: .outbox/")
    args = parser.parse_args(argv)
    for path in render_all(args.out):
        print(path)
    return 0


if __name__ == "__main__":
    # Importing the app builds its settings: in dev-safe they never read .env (the real
    # credentials) and need no LLM key. The fixtures' own settings read nothing at all.
    os.environ["MYCOACH_ENV"] = "dev-safe"
    sys.exit(main(sys.argv[1:]))
