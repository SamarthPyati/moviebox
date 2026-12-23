"""Backups of the library and preferences: everything here that could not be downloaded again.

    python -m app.backup                    save one now
    python -m app.backup restore [FILE]     put one back, the newest unless a file is given

The app saves one whenever it starts or stops, if anything changed since the last. Titles are recorded by
their TMDB id, so a backup also works with a new, empty catalogue: missing titles are fetched again.
"""
import argparse
import json
import logging
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import embeddings
from .config import BACKEND_DIR
from .db import SessionLocal, init_db
from .ingest import import_films
from .models import LOCAL_USER, LibraryEntry, Movie, Preferences
from .tmdb import TMDBClient, get_client

log = logging.getLogger("uvicorn.error")
DIR = BACKEND_DIR / ".backups"
KEEP = 10
REACTION = ("watchlist", "watched", "skipped", "rating")
PREFERENCES = ("tastes", "region", "services")


def files() -> list[Path]:
    """Oldest first."""
    return sorted(DIR.glob("library-*.json"))


def snapshot(session: Session) -> dict:
    rows = session.execute(
        select(LibraryEntry, Movie.kind, Movie.tmdb_id, Movie.title, Movie.year).join(Movie, Movie.id == LibraryEntry.movie_id)
        .where(LibraryEntry.user_id == LOCAL_USER).order_by(LibraryEntry.updated_at, LibraryEntry.movie_id))
    preferences = session.get(Preferences, LOCAL_USER)
    return {
        "preferences": {k: getattr(preferences, k) for k in PREFERENCES} if preferences else None,
        "library": [{"kind": kind, "tmdb_id": tmdb_id, "title": title, "year": year, **{k: getattr(e, k) for k in REACTION},
                     "updated_at": e.updated_at.astimezone(UTC).isoformat()} for e, kind, tmdb_id, title, year in rows],
    }


def save(session: Session) -> Path | None:
    """Write a backup, unless nothing changed. An empty library is never saved, so it cannot push out a good backup."""
    data = snapshot(session)
    if not data["library"]:
        return None
    if existing := files():
        try:
            last = json.loads(existing[-1].read_text())
            if all(last.get(k) == v for k, v in data.items()):
                return None
        except (json.JSONDecodeError, AttributeError):
            pass  # unreadable, so save a good one
    DIR.mkdir(exist_ok=True)
    now = datetime.now(UTC)
    path = DIR / f"library-{now:%Y%m%d-%H%M%S-%f}.json"
    partial = path.with_suffix(".part")
    partial.write_text(json.dumps({"saved_at": now.isoformat(), **data}, ensure_ascii=False, indent=1))
    partial.replace(path)
    for old in files()[:-KEEP]:
        old.unlink()
    return path


def save_quietly() -> None:
    """For the app itself, which should run even if a backup cannot be written."""
    try:
        with SessionLocal() as session:
            save(session)
    except Exception as e:
        log.warning("Could not back up the library: %r", e)


def _find(session: Session, item: dict) -> Movie | None:
    if item["tmdb_id"]:
        found = session.scalar(select(Movie).where(Movie.kind == item["kind"], Movie.tmdb_id == item["tmdb_id"]))
        if found:
            return found
    # The built-in films have no TMDB id until an import links them.
    query = select(Movie).where(Movie.kind == item["kind"], Movie.title == item["title"], Movie.year == item["year"])
    return session.scalar(query.where(Movie.tmdb_id.is_(None)) if item["tmdb_id"] else query)


def restore(session: Session, data: dict, client: TMDBClient | None) -> tuple[int, list[str]]:
    """Titles in the backup get the reactions it holds; any others keep theirs. Returns how many, and the titles not found."""
    if client:
        with ThreadPoolExecutor(8) as pool:
            for kind in ("film", "series"):
                missing = [i["tmdb_id"] for i in data["library"] if i["kind"] == kind and i["tmdb_id"] and not _find(session, i)]
                if missing:
                    import_films(client, session, pool, missing, kind)
    restored, lost = 0, []
    for item in data["library"]:
        movie = _find(session, item)
        if movie is None:
            lost.append(item["title"])
            continue
        session.merge(LibraryEntry(user_id=LOCAL_USER, movie_id=movie.id, updated_at=datetime.fromisoformat(item["updated_at"]),
                                   **{k: item[k] for k in REACTION}))
        restored += 1
    if data.get("preferences"):
        session.merge(Preferences(user_id=LOCAL_USER, **data["preferences"]))
    session.commit()
    return restored, lost


def main() -> None:
    parser = argparse.ArgumentParser(description="Back up or restore your library and preferences")
    parser.add_argument("action", nargs="?", choices=["save", "restore"], default="save")
    parser.add_argument("file", nargs="?", type=Path, help="backup to restore; the newest if left out")
    args = parser.parse_args()
    init_db()
    with SessionLocal() as session:
        if args.action == "save":
            path = save(session)
            print(f"Saved {path}" if path else "Nothing new to back up.")
            return
        path = args.file or next(reversed(files()), None)
        if path is None:
            sys.exit(f"There are no backups in {DIR}")
        try:
            data = json.loads(path.read_text())  # before saving below, which may remove the oldest backup
        except (OSError, json.JSONDecodeError) as e:
            sys.exit(f"Could not read {path}: {e}")
        save(session)  # so that restoring the wrong one can be undone
        embeddings.IN_PROCESS = True
        restored, lost = restore(session, data, get_client())
        print(f"Restored {restored} titles from {path.name}.")
        if lost:
            sys.exit(f"Not in the catalogue, and could not be fetched: {', '.join(lost)}")


if __name__ == "__main__":
    main()
