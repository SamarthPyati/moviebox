"""IMDb ratings, from IMDb's free daily file (personal, non-commercial use only).

A refresh is cheap to repeat: IMDb is asked whether the file changed since our copy, and only answers with
the file (about 9 MB) if it did. Then only films whose rating changed are written.
Run by hand with:  python -m app.imdb
"""
import gzip
import json
import logging
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .config import BACKEND_DIR
from .db import SessionLocal, init_db
from .models import Movie
from .tmdb import TMDBClient, TMDBError, get_client

log = logging.getLogger("uvicorn.error")
URL = "https://datasets.imdbws.com/title.ratings.tsv.gz"
FILE = BACKEND_DIR / ".imdb" / "title.ratings.tsv.gz"
EVERY = timedelta(hours=24)
RETRY_SECONDS = 3600

_running = threading.Lock()
_state_lock = threading.Lock()
_last: dict = {"changed": None, "error": None}


def read_state() -> dict:
    """auto: refresh daily; etag: version of our copy; checked_at: last successful check."""
    state = {"auto": True, "etag": None, "checked_at": None}
    try:
        state.update(json.loads((FILE.parent / "state.json").read_text()))
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    return state


def write_state(**changes) -> None:
    with _state_lock:
        FILE.parent.mkdir(exist_ok=True)
        partial = FILE.parent / "state.json.part"
        partial.write_text(json.dumps({**read_state(), **changes}))
        partial.replace(FILE.parent / "state.json")


def download(http: httpx.Client) -> str | None:
    """Fetch the file if it changed. Returns its new version tag, or None if our copy is current."""
    etag = read_state()["etag"] if FILE.exists() else None
    with http.stream("GET", URL, headers={"If-None-Match": etag} if etag else {}) as r:
        if r.status_code == 304:
            return None
        r.raise_for_status()
        FILE.parent.mkdir(exist_ok=True)
        partial = FILE.with_suffix(".part")
        with partial.open("wb") as f:
            for chunk in r.iter_raw():
                f.write(chunk)
        partial.replace(FILE)
        return r.headers.get("etag", "")


def read_ratings(ids: set[str], path: Path) -> dict[str, tuple[float, int]]:
    found = {}
    with gzip.open(path, "rt", encoding="utf-8") as f:
        next(f)  # header: tconst, averageRating, numVotes
        for line in f:
            imdb_id, rating, votes = line.split("\t")
            if imdb_id in ids:
                found[imdb_id] = (float(rating), int(votes))
    return found


def apply_ratings(session: Session, movie_ids: list[int] | None = None) -> int:
    """Copy ratings from our file to the catalogue. Returns how many ratings changed."""
    if not FILE.exists():
        return 0
    query = select(Movie.id, Movie.imdb_id, Movie.imdb_rating, Movie.imdb_votes).where(Movie.imdb_id.is_not(None))
    if movie_ids is not None:
        query = query.where(Movie.id.in_(movie_ids))
    films = session.execute(query.order_by(Movie.id)).all()  # in order, so that two updates at once cannot block each other
    ratings = read_ratings({m.imdb_id for m in films}, FILE)
    rows, changed = [], 0
    for m in films:
        rating, votes = ratings.get(m.imdb_id, (m.imdb_rating, m.imdb_votes))
        if (rating, votes) != (m.imdb_rating, m.imdb_votes):
            rows.append({"id": m.id, "imdb_rating": rating, "imdb_votes": votes})
            changed += rating != m.imdb_rating
    if rows:
        session.execute(update(Movie), rows)
    session.commit()
    return changed


def link_films(session: Session, client: TMDBClient) -> int:
    """Look up the IMDb id of films imported before the app stored it."""
    movies = list(session.scalars(select(Movie).where(Movie.imdb_id.is_(None), Movie.tmdb_id.is_not(None))))

    def find(m: Movie) -> str | None:
        try:
            return client.imdb_id(m.tmdb_id, m.kind)
        except TMDBError:
            return None

    with ThreadPoolExecutor(12) as pool:
        for m, imdb_id in zip(movies, pool.map(find, movies)):
            m.imdb_id = imdb_id
    session.commit()
    return sum(m.imdb_id is not None for m in movies)


def _refresh(http: httpx.Client | None = None) -> None:
    """Caller must hold _running."""
    try:
        with http or httpx.Client(timeout=60) as conn, SessionLocal() as session:
            linked = link_films(session, client) if (client := get_client()) else 0
            etag = download(conn)
            changed = apply_ratings(session) if etag is not None or linked else 0
        # Saved last: if anything above fails, the next refresh starts over.
        write_state(checked_at=datetime.now(UTC).isoformat(), **({"etag": etag} if etag is not None else {}))
        _last.update(changed=changed, error=None)
        log.info("IMDb ratings: %s, %d changed", "no new file" if etag is None else "new file", changed)
    except Exception as e:
        log.warning("IMDb refresh failed: %r", e)
        _last.update(changed=None, error="Could not update IMDb ratings. Your existing ratings are unchanged.")
    finally:
        _running.release()


def start_refresh() -> bool:
    """Refresh in the background. False if one is already running."""
    if not _running.acquire(blocking=False):
        return False
    threading.Thread(target=_refresh, name="imdb-refresh", daemon=True).start()
    return True


def is_due() -> bool:
    state = read_state()
    checked = state["checked_at"]
    return state["auto"] and (not checked or datetime.now(UTC) - datetime.fromisoformat(checked) >= EVERY)


def status() -> dict:
    state = read_state()
    return {"running": _running.locked(), "auto": state["auto"], "checked_at": state["checked_at"], **_last}


def run_scheduler(stop: threading.Event) -> None:
    while True:
        if is_due():
            start_refresh()
        if stop.wait(RETRY_SECONDS):
            return


if __name__ == "__main__":
    init_db()
    _running.acquire()
    _refresh()
    print(_last["error"] or f"IMDb ratings are up to date ({_last['changed']} changed)")
    sys.exit(bool(_last["error"]))
