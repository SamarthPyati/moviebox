import time
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

import httpx

from .config import settings
from .taxonomy import GENRE_ALIASES, derive_moods

PATHS = {"film": "movie", "series": "tv"}
BASE = "https://api.themoviedb.org/3"
APPEND = "keywords,credits,videos,watch/providers,external_ids,recommendations"


class TMDBError(Exception):
    """Safe to show to the user: never contains the request URL, which can carry the API key."""


class TMDBClient:
    def __init__(self, key: str, transport: httpx.BaseTransport | None = None):
        # A v4 Read Access Token is a JWT and goes in a header; a v3 API key goes in the query string.
        bearer = key.startswith("eyJ")
        self._http = httpx.Client(
            base_url=BASE,
            timeout=15,
            transport=transport,
            headers={"Authorization": f"Bearer {key}"} if bearer else {},
            params={} if bearer else {"api_key": key},
            limits=httpx.Limits(max_connections=20),
        )

    def _get(self, path: str, **params: Any) -> dict:
        for attempt in range(4):
            try:
                r = self._http.get(path, params=params)
            except httpx.HTTPError as e:
                if attempt == 3:
                    raise TMDBError(f"Could not reach TMDB ({type(e).__name__})") from None
                time.sleep(2**attempt / 2)
                continue
            if r.status_code == 429 or r.status_code >= 500:
                if attempt < 3:
                    wait = r.headers.get("Retry-After", "")
                    time.sleep(min(int(wait), 10) if wait.isdigit() else 2**attempt / 2)
                    continue
            if r.status_code == 401:
                raise TMDBError("TMDB rejected the API key")
            if r.status_code == 404:
                raise TMDBError("TMDB has no such title")
            if r.is_error:
                raise TMDBError(f"TMDB returned HTTP {r.status_code}")
            return r.json()
        raise TMDBError("TMDB is unavailable")

    def search(self, query: str, year: int | None = None, kind: str = "film") -> list[dict]:
        extra = {"primary_release_year": year} if year else {}
        return self._get(f"/search/{PATHS[kind]}", query=query, include_adult="false", **extra).get("results", [])

    def discover(self, page: int = 1, kind: str = "film", **params: Any) -> list[dict]:
        return self._get(f"/discover/{PATHS[kind]}", page=page, include_adult="false", **params).get("results", [])

    def details(self, tmdb_id: int, kind: str = "film") -> dict:
        return self._get(f"/{PATHS[kind]}/{tmdb_id}", append_to_response=APPEND)

    def audience(self, tmdb_id: int, kind: str = "film") -> dict:
        return audience_fields(self._get(f"/{PATHS[kind]}/{tmdb_id}", append_to_response="recommendations"))

    def providers(self, tmdb_id: int, kind: str = "film") -> dict:
        return slim_providers(self._get(f"/{PATHS[kind]}/{tmdb_id}/watch/providers").get("results", {}))

    def imdb_id(self, tmdb_id: int, kind: str = "film") -> str | None:
        return self._get(f"/{PATHS[kind]}/{tmdb_id}/external_ids").get("imdb_id") or None


@lru_cache(maxsize=1)
def get_client() -> TMDBClient | None:
    """One shared client: opening a new secure connection for every request is slow."""
    return TMDBClient(settings.tmdb_api_key) if settings.tmdb_api_key else None


def year_of(date: str | None) -> int | None:
    return int(date[:4]) if date else None


def slim_providers(regions: dict) -> dict:
    """Keep only what the page shows. TMDB's full answer is several times larger."""
    return {
        region: {kind: value if kind == "link" else [{k: p.get(k) for k in ("provider_name", "logo_path")} for p in value]
                 for kind, value in offers.items()}
        for region, offers in regions.items()
    }


def weighted_rating(average: float, votes: int, prior_votes: int = 200, prior_mean: float = 6.4) -> float:
    """Pulls films with few votes towards a typical score, so a 9.5 from 20 people doesn't win."""
    return round((votes * average + prior_votes * prior_mean) / (votes + prior_votes), 2)


def is_hidden_gem(quality: float, votes: int, year: int | None, kind: str = "film") -> bool:
    """Well rated but little seen. New releases don't count: they have few votes only because they are new."""
    # Series get higher scores and far fewer votes than films.
    good, low, high = (7.4, 40, 500) if kind == "series" else (6.9, 100, 2000)
    return quality >= good and low <= votes <= high and year is not None and year <= datetime.now(UTC).year - 2


def audience_fields(d: dict) -> dict[str, Any]:
    """What else the same people enjoy, best match first, and the series of films this belongs to."""
    return {"related": [r["id"] for r in d.get("recommendations", {}).get("results", [])],
            "collection_id": (d.get("belongs_to_collection") or {}).get("id")}


def to_fields(d: dict, kind: str = "film") -> dict[str, Any]:
    """Map a TMDB details response onto Movie columns."""
    now = datetime.now(UTC)
    series = kind == "series"
    genres = list(dict.fromkeys(name for g in d.get("genres", []) for name in GENRE_ALIASES.get(g["name"], [g["name"]])))
    keywords = [k["name"] for k in d.get("keywords", {}).get("results" if series else "keywords", [])]
    votes, average = d.get("vote_count") or 0, d.get("vote_average") or 0
    quality = weighted_rating(average, votes, 60, 7.0) if series else weighted_rating(average, votes)
    credits = d.get("credits", {})
    year = year_of(d.get("first_air_date" if series else "release_date"))
    makers = d.get("created_by", []) if series else [c for c in credits.get("crew", []) if c.get("job") == "Director"]
    finished = series and d.get("status") in ("Ended", "Canceled")
    lengths = d.get("episode_run_time") or [None]
    videos = [v for v in d.get("videos", {}).get("results", []) if v.get("site") == "YouTube" and v.get("type") in ("Trailer", "Teaser")]
    videos.sort(key=lambda v: (v["type"] == "Trailer", bool(v.get("official"))), reverse=True)
    return {
        "kind": kind,
        "tmdb_id": d["id"],
        "imdb_id": d.get("imdb_id") or d.get("external_ids", {}).get("imdb_id") or None,
        "title": d.get("title") or d.get("name") or d.get("original_title") or "Untitled",
        "year": year,
        "end_year": year_of(d.get("last_air_date")) if finished else None,
        "seasons": d.get("number_of_seasons") or None,
        "overview": d.get("overview") or "",
        "tagline": d.get("tagline") or "",
        "runtime": (lengths[0] if series else d.get("runtime")) or None,
        "language": d.get("original_language") or "en",
        "genres": genres,
        "keywords": keywords,
        "moods": derive_moods(genres, keywords),
        "quality": quality,
        "vote_count": votes,
        "hidden_gem": is_hidden_gem(quality, votes, year, kind),
        "poster_path": d.get("poster_path"),
        "backdrop_path": d.get("backdrop_path"),
        "trailer_key": videos[0]["key"] if videos else None,
        "directors": [c["name"] for c in makers],
        "cast": [{"name": c["name"], "character": c.get("character") or "", "photo": c.get("profile_path")} for c in credits.get("cast", [])[:12]],
        "providers": slim_providers(d.get("watch/providers", {}).get("results", {})),
        **audience_fields(d),
        "fetched_at": now,
        "providers_at": now,
    }
