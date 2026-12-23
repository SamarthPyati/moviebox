import logging
import os
import signal
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import WEB_DIR, settings
from . import backup, imdb, updates
from .db import SessionLocal, get_session, init_db
from .models import LOCAL_USER, LibraryEntry, Movie, Preferences
from .recommender import closest_titles, recommend
from .service import choices, facet_vectors, find_titles, get_indexes, library_signals, save_movies, seed, shared_themes, streaming
from .taxonomy import INDUSTRIES, MOODS, TASTES
from .tmdb import TMDBClient, TMDBError, get_client, to_fields, year_of

Kind = Literal["film", "series"]
log = logging.getLogger("uvicorn.error")
RATING_STEPS = (6, 7, 7.5, 8, 8.5, 9)  # the lowest IMDb ratings offered
LENGTHS = {90: "Up to 1½ hours", 120: "Up to 2 hours", 150: "Up to 2½ hours", 180: "Up to 3 hours"}
MinRating = Annotated[float, Query(ge=0, le=10, description="Lowest IMDb rating. Leaves out titles without one.")]
MaxRuntime = Annotated[int | None, Query(ge=1, le=1000, description="Longest, in minutes. Leaves out titles of unknown length.")]
SERVICES_SHOWN = 24
REFRESH_AFTER = timedelta(days=3)  # streaming availability changes often


_last_request = time.monotonic()


def quit_when_unused(stop: threading.Event, seconds: float) -> None:
    """Shut the server down once nothing has asked for anything for a while. Open pages check in every minute."""
    while not stop.wait(min(seconds / 4, 60)):
        if time.monotonic() - _last_request > seconds:
            log.info("Not used for a while, so quitting")
            os.kill(os.getpid(), signal.SIGTERM)
            return


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    with SessionLocal() as session:
        seed(session)
        backup.save_quietly()
        get_indexes(session)  # so the first visit is as fast as the rest
    facet_vectors()
    stop = threading.Event()
    threading.Thread(target=imdb.run_scheduler, args=(stop,), name="imdb-scheduler", daemon=True).start()
    threading.Thread(target=updates.run_scheduler, args=(stop,), name="catalogue-updates", daemon=True).start()
    if settings.quit_after_minutes:
        threading.Thread(target=quit_when_unused, args=(stop, settings.quit_after_minutes * 60), name="quit-when-unused", daemon=True).start()
    yield
    stop.set()
    backup.save_quietly()


app = FastAPI(title="MovieBox API", version="0.2.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_origin], allow_methods=["*"], allow_headers=["*"])
app.add_middleware(GZipMiddleware, minimum_size=1000)
api = APIRouter(prefix="/api")


class NoteUse:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        global _last_request
        if scope["type"] == "http":
            _last_request = time.monotonic()
        await self.app(scope, receive, send)


app.add_middleware(NoteUse)

DB = Annotated[Session, Depends(get_session)]
TMDB = Annotated[TMDBClient | None, Depends(get_client)]


class LibraryUpdate(BaseModel):
    """Only the fields sent are changed."""
    watchlist: bool | None = None
    watched: bool | None = None
    skipped: bool | None = None
    rating: int | None = Field(default=None, ge=1, le=5)

    @model_validator(mode="after")
    def consistent(self):
        if self.rating and self.watched is False:
            raise ValueError("A rated film must be watched")
        return self


class PreferencesUpdate(BaseModel):
    tastes: list[str] | None = None
    region: str | None = Field(default=None, pattern="^[A-Z]{2}$")
    services: list[Annotated[str, Field(min_length=1, max_length=100)]] | None = Field(default=None, max_length=100)

    @field_validator("tastes")
    @classmethod
    def known(cls, value):
        if value and (unknown := set(value) - set(TASTES)):
            raise ValueError(f"Unknown tastes: {sorted(unknown)}")
        return value


def state(entry: LibraryEntry | None) -> dict[str, Any]:
    if entry is None:
        return {"watchlist": False, "watched": False, "skipped": False, "rating": None}
    return {"watchlist": entry.watchlist, "watched": entry.watched, "skipped": entry.skipped, "rating": entry.rating}


def card(m: Movie, entry: LibraryEntry | None = None) -> dict[str, Any]:
    return {
        "id": m.id, "kind": m.kind, "end_year": m.end_year, "seasons": m.seasons, "title": m.title, "year": m.year, "genres": m.genres, "overview": m.overview,
        "quality": round(m.quality, 1), "imdb_rating": m.imdb_rating, "imdb_id": m.imdb_id, "hidden_gem": m.hidden_gem, "runtime": m.runtime,
        "poster_path": m.poster_path, "backdrop_path": m.backdrop_path, "moods": m.moods, "library": state(entry),
    }


def entries_for(session: Session, ids: list[int]) -> dict[int, LibraryEntry]:
    rows = session.scalars(select(LibraryEntry).where(LibraryEntry.user_id == LOCAL_USER, LibraryEntry.movie_id.in_(ids)))
    return {e.movie_id: e for e in rows}


def get_preferences(session: Session) -> Preferences:
    return session.get(Preferences, LOCAL_USER) or Preferences(user_id=LOCAL_USER, tastes=[], region=settings.watch_region, services=[])


def on_my_services(session: Session) -> set[int]:
    preferences = get_preferences(session)
    mine = set(preferences.services)
    return {i for i, names in streaming(session, preferences.region).items() if names & mine}


def allowed_ids(session: Session, mine: bool, saved: bool) -> set[int] | None:
    """The titles that "on my services" and "from my watchlist" leave, or None if neither is on."""
    found = on_my_services(session) if mine else None
    if saved:
        watchlist = set(session.scalars(select(LibraryEntry.movie_id).where(LibraryEntry.user_id == LOCAL_USER, LibraryEntry.watchlist)))
        found = watchlist if found is None else found & watchlist
    return found


def offered_services(session: Session, index) -> list[dict[str, Any]]:
    """The services with the most titles here, and any the user has chosen, so that those can always be unticked."""
    preferences = get_preferences(session)
    counts = Counter(name for i, names in streaming(session, preferences.region).items() if i in index.row for name in names)
    names = [name for name, _ in counts.most_common(SERVICES_SHOWN)]
    names += [name for name in preferences.services if name not in names]
    return [{"id": name, "label": name, "count": counts[name]} for name in names]


def get_movie(session: Session, movie_id: int) -> Movie:
    movie = session.get(Movie, movie_id)
    if not movie:
        raise HTTPException(404, "Not found in the catalogue")
    return movie


@api.get("/health")
def health(session: DB):
    return {"app": "MovieBox", "status": "ok", "titles": session.scalar(select(func.count(Movie.id))), "tmdb": bool(settings.tmdb_api_key)}


@api.get("/options")
def options(session: DB, kind: Kind = "film", genre: str | None = None, industry: str | None = None, gems: bool = False,
            rating: MinRating = 0, runtime: MaxRuntime = None, mine: bool = False, saved: bool = False):
    """What can be chosen, with how many titles each choice would leave given the other filters."""
    if industry and industry not in INDUSTRIES:
        raise HTTPException(422, "Unknown industry")
    index = get_indexes(session)[kind]
    genres, languages, ratings, lengths = choices(index, genre, INDUSTRIES[industry][1] if industry else None, gems, rating,
                                                  runtime, allowed_ids(session, mine, saved))
    present = set(index.languages.tolist())
    return {"moods": [{"id": k, "label": f.label} for k, f in MOODS.items()], "tastes": list(TASTES),
            "genres": [{"id": g, "label": g, "count": genres[g]} for g in sorted(frozenset().union(*index.genres))],
            "industries": [{"id": k, "label": label, "count": sum(languages[x] for x in langs)}
                           for k, (label, langs) in INDUSTRIES.items() if langs & present],
            "ratings": [{"id": f"{step:g}", "label": f"{step:g} and up", "count": sum(n for r, n in ratings.items() if r >= step)}
                        for step in RATING_STEPS],
            # Series are left out: many have no known episode length.
            "lengths": [{"id": str(most), "label": label, "count": sum(n for r, n in lengths.items() if r <= most)}
                        for most, label in LENGTHS.items()] if kind == "film" else [],
            "services": offered_services(session, index)}


@api.get("/recommendations")
def recommendations(session: DB, kind: Kind = "film", mood: str = "any", genre: str | None = None,
                    industry: str | None = None, rating: MinRating = 0, runtime: MaxRuntime = None,
                    discovery: Literal["balanced", "hidden-gems"] = "balanced",
                    mine: Annotated[bool, Query(description="Only titles on the streaming services in your preferences")] = False,
                    saved: Annotated[bool, Query(description="Choose from the watchlist instead of from new titles")] = False,
                    limit: int = Query(24, ge=1, le=60),
                    shown: Annotated[str, Query(pattern=r"^(\d{1,9}(,\d{1,9})*)?$", max_length=30000, description="Ids already listed, to get the ones after")] = "",
                    seed: Annotated[int | None, Query(ge=0, lt=2**32, description="Set for a random draw instead of the top matches")] = None):
    if mood != "any" and mood not in MOODS:
        raise HTTPException(422, "Unknown mood")
    if industry and industry not in INDUSTRIES:
        raise HTTPException(422, "Unknown industry")
    entries = list(session.scalars(select(LibraryEntry).where(LibraryEntry.user_id == LOCAL_USER)))
    indexes = get_indexes(session)
    # When choosing from the watchlist, being on it says nothing about which title to pick.
    signals = library_signals([e for e in entries if not (saved and e.watchlist)])
    picks = recommend(
        indexes[kind], facet_vectors(), library=indexes[None], mood=mood, tastes=get_preferences(session).tastes, genre=genre,
        hidden_gems=discovery == "hidden-gems", languages=INDUSTRIES[industry][1] if industry else None, min_rating=rating, max_runtime=runtime, signals=signals,
        exclude={e.movie_id for e in entries if e.watched or e.skipped or (e.watchlist and not saved)},
        watched={e.movie_id for e in entries if e.watched}, shown=[int(i) for i in shown.split(",") if i],
        only=allowed_ids(session, mine, saved), limit=limit, seed=seed,
    )
    movies = {m.id: m for m in session.scalars(select(Movie).where(Movie.id.in_([p.movie_id for p in picks])))}
    themes = shared_themes(session, [(p.movie_id, p.favourite) for p in picks if p.favourite is not None])
    return {"results": [{**card(movies[p.movie_id]), "match_score": p.match_score, "why": p.explain(themes.get(p.movie_id, []))}
                        for p in picks]}


@api.get("/movies/{movie_id}")
def movie_detail(movie_id: int, session: DB, tmdb: TMDB):
    movie = get_movie(session, movie_id)
    if tmdb and movie.tmdb_id and (not movie.fetched_at or datetime.now(UTC) - movie.fetched_at > REFRESH_AFTER):
        try:
            for key, value in to_fields(tmdb.details(movie.tmdb_id, movie.kind), movie.kind).items():
                setattr(movie, key, value)
            session.commit()
        except TMDBError as e:
            log.warning("Showing stored details for film %s: %s", movie_id, e)
    indexes = get_indexes(session)
    ids = closest_titles(indexes[movie.kind], indexes[None], movie_id, 5)
    found = {m.id: m for m in session.scalars(select(Movie).where(Movie.id.in_(ids)))}
    similar = [found[i] for i in ids]
    entries = entries_for(session, [movie_id, *(m.id for m in similar)])
    region = get_preferences(session).region
    offers = movie.providers.get(region, {})
    return {
        **card(movie, entries.get(movie_id)),
        "tagline": movie.tagline, "trailer_key": movie.trailer_key,
        "directors": movie.directors, "cast": movie.cast, "language": movie.language, "tmdb_id": movie.tmdb_id,
        "watch": {
            "region": region,
            "available_data": bool(movie.fetched_at),
            "link": offers.get("link"),
            **{kind: [{"name": p["provider_name"], "logo": p.get("logo_path")} for p in offers.get(kind, [])]
               for kind in ("flatrate", "free", "ads", "rent", "buy")},
        },
        "similar": [card(m, entries.get(m.id)) for m in similar],
    }


def clean_query(q: Annotated[str, Query(min_length=1, max_length=200)]) -> str:
    if not q.strip():
        raise HTTPException(422, "Search query is required")
    return q.strip()


SearchQuery = Annotated[str, Depends(clean_query)]


@api.get("/search")
def search(session: DB, q: SearchQuery):
    """Titles in the catalogue. Separate from /search/more so that these can be shown at once."""
    local, guess = find_titles(session, q)
    entries = entries_for(session, [m.id for m in local])
    return {"results": [card(m, entries.get(m.id)) for m in local], "guess": guess}


@api.get("/search/more")
def search_more(session: DB, tmdb: TMDB, q: SearchQuery):
    """Titles on TMDB that are not in the catalogue yet."""
    if not tmdb:
        return {"more": [], "warning": None}
    kinds = ("film", "series")
    try:
        with ThreadPoolExecutor(2) as pool:
            found = list(pool.map(lambda kind: tmdb.search(q, kind=kind), kinds))
    except TMDBError as e:
        return {"more": [], "warning": str(e)}
    more = []
    for kind, hits in zip(kinds, found):
        known = set(session.scalars(select(Movie.tmdb_id).where(Movie.kind == kind, Movie.tmdb_id.in_([h["id"] for h in hits]))))
        more += [{"tmdb_id": h["id"], "kind": kind, "title": h.get("title") or h.get("name"),
                  "year": year_of(h.get("release_date") or h.get("first_air_date")), "votes": h.get("vote_count") or 0,
                  "poster_path": h.get("poster_path")} for h in hits if h["id"] not in known]
    return {"more": sorted(more, key=lambda h: h["votes"], reverse=True)[:8], "warning": None}


@api.post("/movies/from-tmdb/{kind}/{tmdb_id}")
def add_from_tmdb(kind: Kind, tmdb_id: int, session: DB, tmdb: TMDB):
    existing = session.scalar(select(Movie.id).where(Movie.kind == kind, Movie.tmdb_id == tmdb_id))
    if existing:
        return {"id": existing}
    if not tmdb:
        raise HTTPException(503, "TMDB is not configured")
    try:
        saved = save_movies(session, [to_fields(tmdb.details(tmdb_id, kind), kind)])
        imdb.apply_ratings(session, [m.id for m in saved])
        return {"id": saved[0].id}
    except TMDBError as e:
        raise HTTPException(502, str(e))


@api.get("/library")
def library(session: DB):
    rows = session.execute(
        select(Movie, LibraryEntry).join(LibraryEntry, LibraryEntry.movie_id == Movie.id)
        .where(LibraryEntry.user_id == LOCAL_USER).order_by(LibraryEntry.updated_at.desc())).all()
    return {"results": [card(m, e) for m, e in rows]}


@api.put("/library/{movie_id}")
def update_library(movie_id: int, body: LibraryUpdate, session: DB):
    get_movie(session, movie_id)
    entry = session.get(LibraryEntry, (LOCAL_USER, movie_id))
    if entry is None:
        entry = LibraryEntry(user_id=LOCAL_USER, movie_id=movie_id, watchlist=False, watched=False, skipped=False)
        session.add(entry)
    changes = body.model_dump(exclude_unset=True)
    for key, value in changes.items():
        if value is not None or key == "rating":
            setattr(entry, key, value)
    if changes.get("rating"):
        entry.watched = True
    if not entry.watched:
        entry.rating = None
    # The newest action wins: watching clears the watchlist, saving clears a skip, and so on.
    if changes.get("rating") or changes.get("watched"):
        entry.watchlist = entry.skipped = False
    elif changes.get("skipped"):
        entry.watchlist = False
    elif changes.get("watchlist"):
        entry.skipped = False
    result = state(entry)
    if not (entry.watchlist or entry.watched or entry.skipped):
        if entry in session.new:
            session.expunge(entry)
        else:
            session.delete(entry)
    session.commit()
    return result


class RatingsUpdate(BaseModel):
    auto: bool


@api.get("/ratings")
def ratings_status():
    return imdb.status()


@api.post("/ratings/refresh", status_code=202)
def refresh_ratings():
    imdb.start_refresh()
    return imdb.status()


@api.put("/ratings")
def update_ratings(body: RatingsUpdate):
    imdb.write_state(auto=body.auto)
    if imdb.is_due():
        imdb.start_refresh()
    return imdb.status()


@api.get("/preferences")
def read_preferences(session: DB):
    p = get_preferences(session)
    return {"tastes": p.tastes, "region": p.region, "services": p.services}


@api.put("/preferences")
def update_preferences(body: PreferencesUpdate, session: DB):
    p = session.merge(get_preferences(session))
    for key, value in body.model_dump(exclude_none=True).items():
        setattr(p, key, value)
    session.commit()
    return {"tastes": p.tastes, "region": p.region, "services": p.services}


app.include_router(api)


class WebFiles(StaticFiles):
    """The built pages. Files under _next/static have their contents' fingerprint in the name, so can be kept for good."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        fixed = path.startswith("_next/static/")
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable" if fixed else "no-cache"
        return response


@app.get("/movie/{movie_id:int}", include_in_schema=False)
def old_film_link(movie_id: int):
    return RedirectResponse(f"/movie/?id={movie_id}")


@app.get("/series/{movie_id:int}", include_in_schema=False)
def old_series_link(movie_id: int):
    return RedirectResponse(f"/series/title/?id={movie_id}")


if WEB_DIR.exists():
    app.mount("/", WebFiles(directory=WEB_DIR, html=True))
