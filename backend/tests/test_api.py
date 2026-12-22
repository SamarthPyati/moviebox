from app.main import app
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
    assert client.get("/preferences").json() == {"tastes": [], "region": "IN"}
    client.put("/preferences", json={"tastes": ["Comedy / feel-good"]})
    client.put("/preferences", json={"region": "US"})
    assert client.get("/preferences").json() == {"tastes": ["Comedy / feel-good"], "region": "US"}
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
