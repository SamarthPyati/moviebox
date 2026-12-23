"""Backups, new releases and streaming availability."""
import json
import threading
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import delete, select

from app import backup, imdb, updates
from app.ingest import run, run_new
from app.models import LibraryEntry, Movie, Preferences
from app.service import save_movies, service_name
from app.tmdb import TMDBClient, to_fields
from test_tmdb import KEY, details, fake, handler, series  # noqa: F401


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
    session.add(Preferences(user_id=1, tastes=["Crime / mystery"], region="US", services=["Netflix"]))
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


def test_new_releases_top_up_a_full_catalogue(session, fake):
    assert run_new(fake, session) == 0  # nothing was imported yet, so there is nothing to keep current
    run(fake, session, limit=30)
    asked = []

    def new(request):
        if "/discover/" in request.url.path:
            asked.append(dict(request.url.params))
            return httpx.Response(200, json={"results": [{"id": 9001}, {"id": 9002}] if request.url.params["page"] == "1" else []})
        return handler(request)

    client = TMDBClient(KEY, httpx.MockTransport(new))
    assert run_new(client, session) == 2 and run_new(client, session) == 0
    assert all(p["primary_release_date.lte"] == str(datetime.now(UTC).date()) for p in asked)


def test_updates_run_weekly_and_are_retried_after_a_failure(session, fake, monkeypatch):
    ran = []
    monkeypatch.setattr(updates, "run_new", lambda *a: ran.append(1) or 0)
    updates.run_once(fake, threading.Event())
    updates.run_once(fake, threading.Event())
    assert len(ran) == 1
    imdb.write_state(new_titles_at=(datetime.now(UTC) - timedelta(days=8)).isoformat())

    def fail(*_):
        raise RuntimeError

    monkeypatch.setattr(updates, "run_new", fail)
    with pytest.raises(RuntimeError):
        updates.run_once(fake, threading.Event())
    assert updates.new_titles_due()


def test_only_old_availability_is_refreshed(session, fake):
    old, recent = save_movies(session, [to_fields(details(1)), to_fields(details(2))])
    old.providers, old.providers_at = {}, datetime.now(UTC) - timedelta(days=8)
    recent.providers = {}
    session.commit()
    assert updates.refresh_offers(fake, session, threading.Event()) == 1
    session.refresh(old), session.refresh(recent)
    assert old.providers["IN"]["flatrate"][0]["provider_name"] == "Stream" and recent.providers == {}
    assert updates.refresh_offers(fake, session, threading.Event()) == 0


def test_service_names():
    assert {service_name(n) for n in ("Amazon Prime Video", "Amazon Prime Video with Ads", "Amazon Prime Video Free with Ads")} == {"Amazon Prime Video"}
    assert service_name("Netflix Standard with Ads") == "Netflix"
    assert service_name("MUBI Amazon Channel") == "MUBI Amazon Channel"  # a separate subscription


def test_streaming_filter(client, session):
    offer = lambda kind, name: {kind: [{"provider_name": name, "logo_path": None}]}
    films = [to_fields(details(i)) for i in range(1, 5)]
    films[0]["providers"] = {"IN": offer("flatrate", "Netflix")}
    films[1]["providers"] = {"IN": offer("ads", "Prime with Ads"), "US": offer("flatrate", "Netflix")}
    films[2]["providers"] = {"IN": offer("rent", "Netflix")}  # costs extra, so does not count
    films[3]["providers"] = {}
    ids = [m.id for m in save_movies(session, films)]
    shown = lambda **p: {m["id"] for m in client.get("/recommendations", params={"mine": True, "limit": 60, **p}).json()["results"]}
    services = lambda: {s["id"]: s["count"] for s in client.get("/options").json()["services"]}

    assert services() == {"Netflix": 1, "Prime": 1}
    assert shown() == set()
    client.put("/preferences", json={"services": ["Netflix"]})
    assert shown() == shown(seed=1) == {ids[0]}
    assert [g["count"] for g in client.get("/options", params={"mine": True}).json()["genres"] if g["id"] == "Sci-Fi"] == [1]
    client.put("/preferences", json={"services": ["Netflix", "Prime"]})
    assert shown() == {ids[0], ids[1]}
    client.put("/preferences", json={"region": "US"})
    assert shown() == {ids[1]} and services() == {"Netflix": 1, "Prime": 0}

    session.get(Movie, ids[3]).providers = {"US": offer("free", "Prime")}  # as a refresh would
    session.get(Movie, ids[3]).providers_at = datetime.now(UTC)
    session.commit()
    assert shown() == {ids[1], ids[3]}
    assert client.put("/preferences", json={"services": [""]}).status_code == 422
