"""Keeps the catalogue current while the app runs: new releases once a week.

Without a TMDB key this does nothing. Interrupted work is picked up the next time the app runs.
"""
import logging
import threading
from datetime import UTC, datetime, timedelta

from . import imdb
from .db import SessionLocal
from .ingest import run_new
from .tmdb import TMDBClient, get_client

log = logging.getLogger("uvicorn.error")
NEW_EVERY = timedelta(days=7)
CHECK_SECONDS = 3600


def new_titles_due() -> bool:
    last = imdb.read_state().get("new_titles_at")
    return not last or datetime.now(UTC) - datetime.fromisoformat(last) >= NEW_EVERY


def run_once(client: TMDBClient) -> None:
    with SessionLocal() as session:
        if new_titles_due():
            added = run_new(client, session)
            imdb.write_state(new_titles_at=datetime.now(UTC).isoformat())
            log.info("New releases: %d added", added)


def run_scheduler(stop: threading.Event) -> None:
    client = get_client()
    while client:
        try:
            run_once(client)
        except Exception as e:
            log.warning("Catalogue update failed, will retry: %r", e)
        if stop.wait(CHECK_SECONDS):
            return
