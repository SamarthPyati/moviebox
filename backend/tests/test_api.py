import threading
import time

from sqlalchemy import select

from app import main
from app.main import app
from app.models import Movie
from app.tmdb import get_client


def by_title(client, title):
    return client.get("/search", params={"q": title}).json()["results"][0]["id"]


def recs(client, **params):
    r = client.get("/recommendations", params=params)
    assert r.status_code == 200
    return r.json()["results"]


def test_recommendations_and_filters(client):
    assert len(recs(client)) == 15
    assert all("Horror" in m["genres"] for m in recs(client, genre="Horror"))
    assert all(m["hidden_gem"] for m in recs(client, discovery="hidden-gems"))
    assert client.get("/recommendations", params={"mood": "nope"}).status_code == 422


def test_real_embeddings_match_moods(client):
    assert recs(client, mood="feel-good")[0]["title"] == "The Grand Budapest Hotel"
    assert recs(client, mood="adrenaline")[0]["title"] == "Upgrade"


def test_library_lifecycle(client):
    moon = by_title(client, "Moon")
    url = f"/library/{moon}"
    assert client.put(url, json={"watchlist": True}).json()["watchlist"]
    assert client.put(url, json={"rating": 5}).json() == {"watchlist": False, "watched": True, "skipped": False, "rating": 5}
    assert moon not in [m["id"] for m in recs(client)]
    assert client.get("/library").json()["results"][0]["library"]["rating"] == 5
    assert client.put(url, json={"rating": None}).json()["watched"]
    client.put(url, json={"watched": False})
    assert client.get("/library").json()["results"] == []
    assert moon in [m["id"] for m in recs(client)]


def test_library_rejects_bad_input(client):
    moon = by_title(client, "Moon")
    assert client.put(f"/library/{moon}", json={"rating": 9}).status_code == 422
    assert client.put(f"/library/{moon}", json={"rating": 4, "watched": False}).status_code == 422
    assert client.put("/library/999999", json={"watched": True}).status_code == 404
    assert client.put(f"/library/{moon}", json={"watched": False}).status_code == 200


def test_preferences_persist(client):
    assert client.get("/preferences").json() == {"tastes": [], "region": "IN", "services": []}
    client.put("/preferences", json={"tastes": ["Comedy / feel-good"]})
    client.put("/preferences", json={"region": "US"})
    assert client.get("/preferences").json() == {"tastes": ["Comedy / feel-good"], "region": "US", "services": []}
    assert client.put("/preferences", json={"tastes": ["x"]}).status_code == 422


def test_detail_without_tmdb(client):
    d = client.get(f"/movies/{by_title(client, 'Moon')}").json()
    assert len(d["similar"]) == 5 and d["watch"]["available_data"] is False
    assert client.get("/movies/999999").status_code == 404


def test_search_treats_wildcards_literally(client):
    assert client.get("/search", params={"q": "%"}).json()["results"] == []
    assert client.get("/search", params={"q": "  "}).status_code == 422


def test_tmdb_client_dependency_is_off(client):
    assert get_client() is None and not app.dependency_overrides


def test_industry_filter(client):
    assert [m["title"] for m in recs(client, industry="japanese")] == ["Perfect Blue"]
    assert recs(client, industry="sandalwood") == []
    assert client.get("/recommendations", params={"industry": "nope"}).status_code == 422
    # Only industries that have films are offered.
    assert [i["id"] for i in client.get("/options").json()["industries"]] == ["english", "japanese"]


def test_imdb_rating_filter(client, session):
    films = list(session.scalars(select(Movie).order_by(Movie.id)))
    everything = len(recs(client, limit=60))
    for film, rating in zip(films, (8.5, 8.0, 7.9)):
        film.imdb_rating, film.imdb_votes = rating, 100
    session.commit()
    assert {m["title"] for m in recs(client, rating=8, limit=60)} == {films[0].title, films[1].title}
    assert {m["title"] for m in recs(client, rating=8, limit=60, seed=1)} == {films[0].title, films[1].title}
    assert len(recs(client, limit=60)) == everything  # titles without a rating are only left out when asked
    assert client.get("/recommendations", params={"rating": 11}).status_code == 422

    count = lambda **p: {r["id"]: r["count"] for r in client.get("/options", params=p).json()["ratings"]}
    assert count() == {"6": 3, "7": 3, "7.5": 3, "8": 2, "8.5": 1, "9": 0}
    assert count(rating=8.5) == count()  # what choosing another rating instead would give
    genre = films[0].genres[0]
    narrowed = {g["id"]: g["count"] for g in client.get("/options", params={"rating": 8.5}).json()["genres"]}
    assert narrowed[genre] == 1 and sum(narrowed.values()) == len(films[0].genres)

    films[2].imdb_rating, films[2].imdb_votes = 8.2, 101  # as a ratings refresh would
    session.commit()
    assert len(recs(client, rating=8, limit=60)) == 3


def test_quits_only_once_unused(client, monkeypatch):
    quits = []
    monkeypatch.setattr(main.os, "kill", lambda *a: quits.append(time.monotonic()))
    client.get("/health")
    watcher = threading.Thread(target=main.quit_when_unused, args=(threading.Event(), 0.4))
    watcher.start()
    for _ in range(8):  # an open page checking in
        time.sleep(0.1)
        client.get("/health")
    assert not quits
    last = time.monotonic()
    watcher.join(3)
    assert len(quits) == 1 and quits[0] - last > 0.3


def test_search_forgives_punctuation_accents_and_typos(client, session):
    films = list(session.scalars(select(Movie).order_by(Movie.id).limit(3)))
    for film, title in zip(films, ("Spider-Man: Homecoming", "Amélie", "Interstellar")):
        film.title = title
    session.commit()

    def found(q):
        d = client.get("/search", params={"q": q}).json()
        return [m["title"] for m in d["results"]], d["guess"]

    assert found("spiderman") == found("Spider Man") == (["Spider-Man: Homecoming"], False)
    assert found("amelie") == (["Amélie"], False)
    assert found("intersteler") == (["Interstellar"], True)
    assert found("zzzzqqqq") == ([], True)
    assert found("xqz") == ([], False)


def test_length_filter(client, session):
    films = list(session.scalars(select(Movie).order_by(Movie.id)))
    for film, runtime in zip(films, (85, 120, None, *[200] * 12)):
        film.runtime = runtime
        film.imdb_votes = 1  # so that the catalogue in memory is read again
    session.commit()
    titles = lambda **p: {m["title"] for m in recs(client, **p)}
    assert titles(runtime=90) == {films[0].title}
    assert titles(runtime=120) == titles(runtime=120, seed=1) == {films[0].title, films[1].title}
    assert len(titles()) == 15  # unknown lengths are only left out when asked
    count = lambda **p: {c["id"]: c["count"] for c in client.get("/options", params=p).json()["lengths"]}
    assert count() == count(runtime=90) == {"90": 1, "120": 2, "150": 2, "180": 2}
    assert count(kind="series") == {}
    assert sum(g["count"] for g in client.get("/options", params={"runtime": 90}).json()["genres"]) == len(films[0].genres)


def test_pick_from_watchlist(client):
    moon, blue, upgrade = (by_title(client, t) for t in ("Moon", "Perfect Blue", "Upgrade"))
    assert recs(client, saved=True) == []
    client.put(f"/library/{moon}", json={"watchlist": True})
    client.put(f"/library/{upgrade}", json={"watchlist": True})
    client.put(f"/library/{blue}", json={"rating": 5})
    ids = lambda **p: [m["id"] for m in recs(client, **p)]
    assert set(ids(saved=True)) == set(ids(saved=True, seed=3)) == {moon, upgrade}
    assert ids(saved=True, mood="adrenaline")[0] == upgrade
    assert all("watchlist" not in m["why"] for m in recs(client, saved=True))  # a title is not its own reason
    assert not {moon, upgrade} & set(ids())  # still left out of ordinary picks
    assert ids(saved=True, mine=True) == []
    assert sum(r["count"] for r in client.get("/options", params={"saved": True}).json()["lengths"][-1:]) == 2
