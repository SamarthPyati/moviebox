"""Backups."""
import json

import pytest
from sqlalchemy import delete, select

from app import backup, imdb
from app.models import LibraryEntry, Movie, Preferences
from app.service import save_movies
from app.tmdb import to_fields
from test_tmdb import details, fake, series  # noqa: F401


@pytest.fixture(autouse=True)
def own_folders(tmp_path, monkeypatch):
    monkeypatch.setattr(backup, "DIR", tmp_path / "backups")
    monkeypatch.setattr(imdb, "FILE", tmp_path / "imdb" / "r.gz")


def rate(session, movie_id, rating):
    session.merge(LibraryEntry(user_id=1, movie_id=movie_id, watchlist=False, watched=True, skipped=False, rating=rating))
    session.commit()


def test_backup_only_when_something_changed_and_keeps_the_newest(session):
    assert backup.save(session) is None  # nothing in the library yet
    film = session.scalars(select(Movie.id)).first()
    rate(session, film, 5)
    first = backup.save(session)
    assert first and backup.save(session) is None
    for i in range(backup.KEEP + 2):
        rate(session, film, 1 + i % 5)
        backup.save(session)
    assert len(backup.files()) == backup.KEEP and first not in backup.files()
    session.execute(delete(LibraryEntry))
    session.commit()
    assert backup.save(session) is None and len(backup.files()) == backup.KEEP


def test_a_damaged_backup_does_not_stop_the_next(session):
    rate(session, session.scalars(select(Movie.id)).first(), 5)
    backup.save(session).write_text("{")
    assert backup.save(session)


def test_restore_into_a_new_catalogue(session, fake):
    save_movies(session, [to_fields(details(777))])
    save_movies(session, [to_fields(series(777), "series")])
    for m in session.scalars(select(Movie).where(Movie.tmdb_id == 777)).all():
        rate(session, m.id, 5 if m.kind == "film" else 2)
    moon = session.scalar(select(Movie).where(Movie.title == "Moon"))  # built in, without a TMDB id
    rate(session, moon.id, 4)
    session.add(Preferences(user_id=1, tastes=["Crime / mystery"], region="US"))
    session.commit()
    data = json.loads(backup.save(session).read_text())
    before = backup.snapshot(session)

    session.execute(delete(Preferences))
    session.execute(delete(LibraryEntry))
    session.execute(delete(Movie).where(Movie.tmdb_id == 777))
    session.commit()
    session.expunge_all()
    restored, lost = backup.restore(session, data, None)  # without TMDB, what is missing is reported
    assert restored == 1 and sorted(lost) == ["Film", "Show 777"]
    restored, lost = backup.restore(session, data, fake)
    assert (restored, lost) == (3, [])
    after = backup.snapshot(session)
    strip = lambda s: sorted((e["kind"], e["tmdb_id"] or 0, e["rating"], e["updated_at"]) for e in s["library"])
    assert strip(after) == strip(before) and after["preferences"] == before["preferences"]
