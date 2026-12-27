"""Render loads this file from the service root before starting its workers."""
import os
from pathlib import Path
import secrets
import subprocess
import sys


def on_starting(server):
    if os.getenv("RENDER") != "true":
        return

    # One signing key for the whole demo instance, including replacement workers.
    if not os.environ.get("DJANGO_SECRET_KEY"):
        os.environ["DJANGO_SECRET_KEY"] = secrets.token_urlsafe(64)

    # SQLite lives on the running instance. Fail startup if migrations fail.
    server.log.info("Applying TrinityEd database migrations before serving requests")
    subprocess.run(
        [sys.executable, "manage.py", "migrate", "--noinput"],
        cwd=Path(__file__).resolve().parent,
        check=True,
    )
    if os.environ.get("TRINITY_REVIEWER_HASH"):
        subprocess.run(
            [sys.executable, "manage.py", "bootstrap_reviewer"],
            cwd=Path(__file__).resolve().parent,
            check=True,
        )
