from datetime import UTC, datetime, timedelta

import gzip

import httpx
import numpy as np
import pytest
from sqlalchemy import select

from app import tmdb as tmdb_module
from app import embeddings, imdb
from app.ingest import link_seed_films, run, run_languages, run_series
from app.main import app
from app.models import LibraryEntry, Movie
from app.service import get_indexes, save_movies
from app.tmdb import TMDBClient, TMDBError, get_client, is_hidden_gem, to_fields

KEY = "secret-key"


def details(tmdb_id, title="Film", **kw):
    return {"id": tmdb_id, "title": title, "release_date": "2009-06-12", "imdb_id": f"tt{tmdb_id}", "overview": f"A story about {title}.", "runtime": 97,
            "original_language": "en", "genres": [{"name": "Science Fiction"}], "vote_average": 7.6, "vote_count": 900,
            "poster_path": "/p.jpg", "keywords": {"keywords": [{"name": "time loop"}]},
            "credits": {"cast": [{"name": "Actor", "character": "Lead", "profile_path": None}], "crew": [{"name": "Dir", "job": "Director"}]},
            "videos": {"results": [{"site": "YouTube", "type": "Teaser", "key": "t"}, {"site": "YouTube", "type": "Trailer", "official": True, "key": "ok"}]},
            "watch/providers": {"results": {"IN": {"link": "https://x", "flatrate": [{"provider_name": "Stream", "logo_path": "/l.jpg"}]}}}, **kw}


def series(tmdb_id):
    d = details(tmdb_id)
    for key in ("title", "release_date", "runtime", "imdb_id"):
        del d[key]
    return {**d, "name": f"Show {tmdb_id}", "first_air_date": "2018-07-06", "last_air_date": "2019-08-15", "status": "Ended",
            "number_of_seasons": 2, "episode_run_time": [50], "created_by": [{"name": "Maker"}], "external_ids": {"imdb_id": f"tt{tmdb_id}"},
            "genres": [{"name": "Sci-Fi & Fantasy"}], "keywords": {"results": [{"name": "time loop"}]}}


def handler(request):
    path = request.url.path
    if path.endswith("/search/tv"):
        return httpx.Response(200, json={"results": [{"id": 777, "name": "Show 777", "first_air_date": "2018-07-06", "vote_count": 9}]})
    if path.endswith("/discover/tv"):
        page = int(request.url.params["page"])
        return httpx.Response(200, json={"results": [{"id": page * 100 + i} for i in range(20)]})
    if "/tv/" in path and not path.endswith(("/external_ids", "/providers")):
        return httpx.Response(200, json=series(int(path.rsplit("/", 1)[1])))
    if path.endswith("/search/movie"):
        return httpx.Response(200, json={"results": [{"id": 17431, "title": "Moon", "release_date": "2009-06-12", "vote_count": 99}] if request.url.params["query"] == "Moon" else []})
    if path.endswith("/discover/movie"):
        page = int(request.url.params["page"])
        return httpx.Response(200, json={"results": [{"id": page * 100 + i} for i in range(20)]})
    if path.endswith("/external_ids"):
        return httpx.Response(200, json={"imdb_id": "tt" + path.split("/")[-2]})
    if path.endswith("/watch/providers"):
        return httpx.Response(200, json={"id": 1, **details(1)["watch/providers"]})
    tmdb_id = int(path.rsplit("/", 1)[1])
    return httpx.Response(200, json=details(tmdb_id, "Moon" if tmdb_id == 17431 else f"Film {tmdb_id}"))


@pytest.fixture
def fake():
    return TMDBClient(KEY, httpx.MockTransport(handler))


def test_mapping():
    f = to_fields(details(1))
    assert f["genres"] == ["Sci-Fi"] and f["moods"] == ["mind-bending"] and f["trailer_key"] == "ok"
    assert f["directors"] == ["Dir"] and f["hidden_gem"] and f["year"] == 2009
    sparse = to_fields({"id": 2, "title": "Bare", "release_date": "", "runtime": 0})
    assert sparse["year"] is None and sparse["runtime"] is None and sparse["providers"] == {}


@pytest.mark.parametrize("status", [401, 404, 418, 503])
def test_errors_never_leak_the_key(status, monkeypatch):
    monkeypatch.setattr(tmdb_module.time, "sleep", lambda _: None)
    with pytest.raises(TMDBError) as e:
        TMDBClient(KEY, httpx.MockTransport(lambda r: httpx.Response(status))).details(1)
    assert KEY not in str(e.value)


def test_retries_when_rate_limited(monkeypatch):
    monkeypatch.setattr(tmdb_module.time, "sleep", lambda _: None)
    replies = iter([httpx.Response(429), httpx.Response(200, json=details(5))])
    assert TMDBClient(KEY, httpx.MockTransport(lambda r: next(replies))).details(5)["id"] == 5


def test_import_keeps_ratings_and_can_be_rerun(session, fake):
    moon = session.scalar(select(Movie).where(Movie.title == "Moon"))
    session.add(LibraryEntry(user_id=1, movie_id=moon.id, watched=True, rating=5))
    session.commit()
    run(fake, session, limit=30)
    session.refresh(moon)
    assert moon.tmdb_id == 17431 and moon.poster_path == "/p.jpg"
    assert session.get(LibraryEntry, (1, moon.id)).rating == 5
    assert len(session.scalars(select(Movie.id).where(Movie.tmdb_id.is_not(None))).all()) == 30
    assert run(fake, session, limit=30) == 0


def test_add_from_search_then_view_providers(client, fake):
    app.dependency_overrides[get_client] = lambda: fake
    assert client.get("/search/more", params={"q": "Moon"}).json()["more"][0]["tmdb_id"] == 17431
    new = client.post("/movies/from-tmdb/film/777").json()["id"]
    assert client.post("/movies/from-tmdb/film/777").json()["id"] == new
    d = client.get(f"/movies/{new}").json()
    assert d["watch"]["flatrate"] == [{"name": "Stream", "logo": "/l.jpg"}] and d["trailer_key"] == "ok"
    client.put("/preferences", json={"region": "US"})
    assert client.get(f"/movies/{new}").json()["watch"]["flatrate"] == []


def test_stale_details_survive_a_tmdb_outage(client, session, fake, monkeypatch):
    monkeypatch.setattr(tmdb_module.time, "sleep", lambda _: None)
    app.dependency_overrides[get_client] = lambda: fake
    new = client.post("/movies/from-tmdb/film/777").json()["id"]
    session.get(Movie, new).fetched_at = datetime.now(UTC) - timedelta(days=30)
    session.commit()
    app.dependency_overrides[get_client] = lambda: TMDBClient(KEY, httpx.MockTransport(lambda r: httpx.Response(503)))
    assert client.get(f"/movies/{new}").json()["title"] == "Film 777"


def test_new_releases_are_not_hidden_gems():
    this_year = datetime.now(UTC).year
    assert is_hidden_gem(7.5, 500, 1998)
    assert not is_hidden_gem(7.5, 500, this_year) and not is_hidden_gem(7.5, 500, None)
    assert not is_hidden_gem(7.5, 9000, 1998)


def test_duplicate_seed_film_is_merged_with_its_rating(session, fake):
    seed_moon = session.scalar(select(Movie).where(Movie.title == "Moon"))
    save_movies(session, [to_fields(details(17431, "Moon", release_date="2010-01-01"))])
    session.add(LibraryEntry(user_id=1, movie_id=seed_moon.id, watched=True, rating=4))
    session.commit()
    link_seed_films(session, fake)
    moon = session.scalars(select(Movie).where(Movie.title == "Moon")).one()
    assert moon.tmdb_id == 17431 and session.get(LibraryEntry, (1, moon.id)).rating == 4


@pytest.fixture
def ratings_file(tmp_path, monkeypatch):
    path = tmp_path / "ratings.tsv.gz"
    with gzip.open(path, "wt") as f:
        f.write("tconst\taverageRating\tnumVotes\ntt777\t8.1\t1234\ntt999999\t2.0\t5\n")
    monkeypatch.setattr(imdb, "FILE", path)
    return path


def test_imdb_rating_is_added_to_older_films(session, fake, ratings_file):
    film = save_movies(session, [{**to_fields(details(777)), "imdb_id": None}])[0]
    assert imdb.link_films(session, fake) == 1
    assert imdb.apply_ratings(session) == 1
    session.refresh(film)
    assert (film.imdb_id, film.imdb_rating, film.imdb_votes) == ("tt777", 8.1, 1234)


def test_film_added_from_search_gets_its_imdb_rating(client, fake, ratings_file):
    app.dependency_overrides[get_client] = lambda: fake
    new = client.post("/movies/from-tmdb/film/777").json()["id"]
    assert client.get(f"/movies/{new}").json()["imdb_rating"] == 8.1


def test_missing_ratings_file_is_fine(session, tmp_path, monkeypatch):
    monkeypatch.setattr(imdb, "FILE", tmp_path / "none.gz")
    assert imdb.apply_ratings(session) == 0


class FakeIMDb:
    """Serves one version of the file and honours If-None-Match, like the real server."""

    def __init__(self, body):
        self.body, self.etag, self.sent, self.down = body, '"v1"', 0, False

    def client(self):
        def handle(request):
            if self.down:
                return httpx.Response(503)
            if request.headers.get("If-None-Match") == self.etag:
                return httpx.Response(304)
            self.sent += 1
            return httpx.Response(200, stream=httpx.ByteStream(self.body), headers={"etag": self.etag})
        return httpx.Client(transport=httpx.MockTransport(handle))


def refresh(server):
    assert imdb._running.acquire(blocking=False)
    imdb._refresh(server.client())
    return imdb.status()


def ratings_body(rating):
    return gzip.compress(f"tconst\taverageRating\tnumVotes\ntt777\t{rating}\t10\n".encode())


def test_refresh_downloads_only_when_imdb_has_a_new_file(session, tmp_path, monkeypatch):
    monkeypatch.setattr(imdb, "FILE", tmp_path / "r.gz")
    save_movies(session, [to_fields(details(777))])
    server = FakeIMDb(ratings_body(8.1))
    assert imdb.is_due()
    assert refresh(server)["changed"] == 1 and server.sent == 1
    assert not imdb.is_due()
    assert refresh(server)["changed"] == 0 and server.sent == 1  # 304: nothing downloaded
    server.body, server.etag = ratings_body(8.3), '"v2"'
    assert refresh(server)["changed"] == 1 and server.sent == 2
    imdb.FILE.unlink()  # a lost file is fetched again despite the saved tag
    refresh(server)
    assert server.sent == 3


def test_failed_refresh_keeps_ratings_and_stays_due(session, tmp_path, monkeypatch):
    monkeypatch.setattr(imdb, "FILE", tmp_path / "r.gz")
    save_movies(session, [to_fields(details(777))])
    server = FakeIMDb(ratings_body(8.1))
    refresh(server)
    old = (datetime.now(UTC) - timedelta(hours=25)).isoformat()
    imdb.write_state(checked_at=old)
    server.down = True
    result = refresh(server)
    assert result["error"] and not result["running"] and result["checked_at"] == old and imdb.is_due()
    assert session.scalar(select(Movie.imdb_rating).where(Movie.tmdb_id == 777)) == 8.1


def test_automatic_refresh_can_be_switched_off_and_runs_once_at_a_time(client, tmp_path, monkeypatch):
    monkeypatch.setattr(imdb, "FILE", tmp_path / "r.gz")
    assert client.put("/ratings", json={"auto": False}).json()["auto"] is False
    assert not imdb.is_due()
    with imdb._running:
        assert imdb.start_refresh() is False
        assert client.post("/ratings/refresh").json()["running"]


def test_language_top_up_skips_films_already_imported(session, fake):
    assert run_languages(fake, session, ["kn"], per_language=40) == 40
    assert run_languages(fake, session, ["kn"], per_language=40) == 0


def test_series_mapping():
    f = to_fields(series(5), "series")
    assert (f["title"], f["year"], f["end_year"], f["seasons"], f["runtime"]) == ("Show 5", 2018, 2019, 2, 50)
    assert f["genres"] == ["Sci-Fi", "Fantasy"] and f["directors"] == ["Maker"]
    assert f["imdb_id"] == "tt5" and f["moods"] == ["mind-bending"]
    assert to_fields({**series(5), "status": "Returning Series"}, "series")["end_year"] is None


def test_film_and_series_can_share_a_tmdb_id(client, fake):
    app.dependency_overrides[get_client] = lambda: fake
    film = client.post("/movies/from-tmdb/film/777").json()["id"]
    show = client.post("/movies/from-tmdb/series/777").json()["id"]
    assert film != show and client.post("/movies/from-tmdb/series/777").json()["id"] == show
    detail = client.get(f"/movies/{show}").json()
    assert detail["kind"] == "series" and detail["title"] == "Show 777" and detail["similar"] == []


def test_series_are_recommended_separately_but_share_taste(client, session, fake):
    assert run_series(fake, session, limit=20) == 20
    assert run_series(fake, session, limit=20) == 0
    get = lambda **p: client.get("/recommendations", params={"limit": 60, **p}).json()["results"]
    assert {m["kind"] for m in get()} == {"film"} and {m["kind"] for m in get(kind="series")} == {"series"}
    moon = client.get("/search", params={"q": "Moon"}).json()["results"][0]["id"]
    assert get(kind="series")[0]["match_score"] is None
    client.put(f"/library/{moon}", json={"rating": 5})
    assert get(kind="series")[0]["match_score"] is not None  # a loved film now shapes series picks
    assert client.get("/options", params={"kind": "series"}).json()["genres"] == [{"id": g, "label": g, "count": 20} for g in ("Fantasy", "Sci-Fi")]


def test_only_displayed_provider_details_are_kept():
    d = details(1)
    d["watch/providers"]["results"]["IN"]["flatrate"][0] |= {"provider_id": 8, "display_priority": 1}
    assert to_fields(d)["providers"]["IN"] == {"link": "https://x", "flatrate": [{"provider_name": "Stream", "logo_path": "/l.jpg"}]}


def test_indexes_share_one_copy_of_the_vectors(session, fake):
    run_series(fake, session, limit=20)
    indexes = get_indexes(session)
    assert (len(indexes[None].ids), len(indexes["film"].ids), len(indexes["series"].ids)) == (35, 15, 20)
    assert indexes["series"].vectors.base is indexes[None].vectors.base
    moon = session.scalar(select(Movie).where(Movie.title == "Moon"))
    assert np.allclose(indexes["film"].vectors[indexes["film"].row[moon.id]], np.asarray(moon.embedding))


def test_helper_process_gives_the_same_vectors(monkeypatch):
    texts = ["A quiet film about the sea.", "Ünïcode — और हिन्दी"]
    here = embeddings.embed(texts)
    monkeypatch.setattr(embeddings, "IN_PROCESS", False)
    assert np.allclose(embeddings.embed(texts), here, atol=1e-5)
