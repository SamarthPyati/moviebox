"""Keeps the catalogue current while the app runs: new releases once a week, and where each title is streaming.

Without a TMDB key this does nothing. Interrupted work is picked up the next time the app runs.
"""
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from . import imdb
from .db import SessionLocal
from .ingest import run_new
from .models import Movie
from .tmdb import TMDBClient, TMDBError, get_client

log = logging.getLogger("uvicorn.error")
NEW_EVERY = timedelta(days=7)
OFFERS_LAST = timedelta(days=7)
CHECK_SECONDS = 3600
WORKERS = 4  # gentle, as someone may be using the app
BATCH = 100


def new_titles_due() -> bool:
    last = imdb.read_state().get("new_titles_at")
    return not last or datetime.now(UTC) - datetime.fromisoformat(last) >= NEW_EVERY


def refresh_offers(client: TMDBClient, session: Session, stop: threading.Event) -> int:
    """Update where titles are streaming, oldest first. Returns how many were checked."""
    age = func.coalesce(Movie.providers_at, Movie.fetched_at)
    todo = session.execute(select(Movie.id, Movie.tmdb_id, Movie.kind).where(
        Movie.tmdb_id.is_not(None), age < datetime.now(UTC) - OFFERS_LAST).order_by(age)).all()
    session.commit()  # do not hold a transaction open while waiting for TMDB

    def fetch(row):
        try:
            return {"id": row.id, "providers": client.providers(row.tmdb_id, row.kind), "providers_at": datetime.now(UTC)}
        except TMDBError:
            return None

    done = 0
    with ThreadPoolExecutor(WORKERS) as pool:
        for start in range(0, len(todo), BATCH):
            if stop.is_set():
                break
            found = [f for f in pool.map(fetch, todo[start : start + BATCH]) if f]
            if not found:  # TMDB is most likely down, so leave the rest for later
                break
            session.execute(update(Movie), sorted(found, key=lambda f: f["id"]))
            session.commit()
            done += len(found)
    return done


def run_once(client: TMDBClient, stop: threading.Event) -> None:
    with SessionLocal() as session:
        if new_titles_due():
            added = run_new(client, session)
            imdb.write_state(new_titles_at=datetime.now(UTC).isoformat())
            log.info("New releases: %d added", added)
        if checked := refresh_offers(client, session, stop):
            log.info("Streaming availability: %d titles checked", checked)


def run_scheduler(stop: threading.Event) -> None:
    client = get_client()
    while client:
        try:
            run_once(client, stop)
        except Exception as e:
            log.warning("Catalogue update failed, will retry: %r", e)
        if stop.wait(CHECK_SECONDS):
            return
