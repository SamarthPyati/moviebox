"""Loads the catalogue into the recommender's index and stores films."""
import re
import threading
from collections import Counter
from collections.abc import Iterable
from datetime import UTC, datetime
from functools import lru_cache

import numpy as np
from sqlalchemy import LargeBinary, cast, func, select
from sqlalchemy.dialects.postgresql import JSONB, JSONPATH
from sqlalchemy.orm import Session

from . import embeddings
from .catalogue import MOVIES
from .graph import Audience
from .models import EMBEDDING_DIM, LibraryEntry, Movie
from .recommender import RATING_SIGNAL, SKIP_SIGNAL, WATCHED_SIGNAL, WATCHLIST_SIGNAL, Index
from .taxonomy import MOODS, TASTES

ALIKE_ENOUGH = 0.45  # 0..1, how close a misspelled title must be

_lock = threading.Lock()
_cached: tuple[tuple, dict[str | None, Index]] | None = None


def get_indexes(session: Session) -> dict[str | None, Index]:
    """The catalogue in memory, by kind, with everything under None. Rebuilt only when titles are added or
    re-embedded, or IMDb ratings change. The kinds are slices of one matrix, so the vectors are held once."""
    global _cached
    version = tuple(session.execute(select(func.count(Movie.id), func.max(Movie.embedded_at), func.sum(Movie.imdb_votes))).one())
    with _lock:
        if _cached is None or _cached[0] != version:
            _cached = (version, _load(session))
        return _cached[1]


def _load(session: Session) -> dict[str | None, Index]:
    # vector_send is pgvector's binary form: a 4-byte header, then big-endian floats. Far cheaper than text.
    rows = session.execute(select(
        Movie.kind, Movie.id, func.vector_send(Movie.embedding, type_=LargeBinary).label("vector"), Movie.title, Movie.genres,
        Movie.moods, Movie.quality, Movie.hidden_gem, Movie.language, Movie.year, Movie.imdb_rating, Movie.runtime,
        Movie.collection_id, Movie.directors, Movie.tmdb_id, Movie.related,
        func.jsonb_path_query_array(Movie.cast, cast("$[0 to 2].name", JSONPATH), type_=JSONB).label("leads"),
    ).order_by(Movie.kind, Movie.id)).all()
    vectors = np.empty((len(rows), EMBEDDING_DIM), dtype=np.float32)
    for i, r in enumerate(rows):
        vectors[i] = np.frombuffer(r.vector, dtype=">f4", offset=4)

    where = {(r.kind, r.tmdb_id): i for i, r in enumerate(rows) if r.tmdb_id}
    edges = []
    for i, r in enumerate(rows):
        for rank, tmdb_id in enumerate(r.related or []):
            if (to := where.get((r.kind, tmdb_id))) is not None:
                edges.append((i, to, max(0.5, 1 - rank * 0.025)))
    audience = Audience(len(rows), edges)

    def part(start: int, stop: int) -> Index:
        chunk = rows[start:stop]
        return Index(
            ids=np.array([r.id for r in chunk], dtype=int),
            vectors=vectors[start:stop],
            titles=[r.title for r in chunk],
            genres=[frozenset(r.genres) for r in chunk],
            moods=[frozenset(r.moods) for r in chunk],
            quality=np.array([r.quality for r in chunk], dtype=float),
            hidden_gem=np.array([r.hidden_gem for r in chunk], dtype=bool),
            languages=np.array([r.language for r in chunk], dtype=str),
            ratings=np.array([r.imdb_rating or 0 for r in chunk], dtype=float),
            runtimes=np.array([r.runtime or 0 for r in chunk], dtype=int),
            years=np.array([r.year or 0 for r in chunk], dtype=int),
            collections=np.array([r.collection_id or 0 for r in chunk], dtype=int),
            directors=[frozenset(r.directors) for r in chunk],
            leads=[frozenset(r.leads or ()) for r in chunk],
            audience=audience if stop - start == len(rows) else None,
            offset=start,
        )

    films = sum(r.kind == "film" for r in rows)
    return {None: part(0, len(rows)), "film": part(0, films), "series": part(films, len(rows))}


_offers: tuple[tuple, dict[int, frozenset[str]]] | None = None


def service_name(provider: str) -> str:
    """One name for a service's plans with and without adverts, which show the same titles."""
    return re.sub(r"( Free| Standard| Basic)? with Ads$", "", provider.strip())


def streaming(session: Session, region: str) -> dict[int, frozenset[str]]:
    """The services that show each title at no extra cost, for titles on any. Kept until availability is refreshed."""
    global _offers
    version = (region, *session.execute(select(func.count(Movie.id), func.max(func.coalesce(Movie.providers_at, Movie.fetched_at)))).one())
    with _lock:
        if _offers is None or _offers[0] != version:
            here = Movie.providers[region]
            rows = session.execute(select(Movie.id, here["flatrate"], here["free"], here["ads"]).where(Movie.providers.has_key(region)))
            found = {i: frozenset(service_name(p["provider_name"]) for offers in kinds for p in offers or ()) for i, *kinds in rows}
            _offers = (version, {i: names for i, names in found.items() if names})
        return _offers[1]


@lru_cache(maxsize=1)
def facet_vectors() -> dict[str, np.ndarray]:
    facets = {**MOODS, **TASTES}
    return dict(zip(facets, embeddings.embed_cached([f.text for f in facets.values()])))


def library_signals(entries: list[LibraryEntry]) -> dict[int, float]:
    signals = {}
    for e in entries:
        if e.rating:
            signals[e.movie_id] = RATING_SIGNAL[e.rating]
        elif e.skipped:
            signals[e.movie_id] = SKIP_SIGNAL
        elif e.watchlist:
            signals[e.movie_id] = WATCHLIST_SIGNAL
        elif e.watched:
            signals[e.movie_id] = WATCHED_SIGNAL
    return signals


# Keywords that say how a title was made or released rather than what it is like.
NOT_THEMES = {"sequel", "prequel", "remake", "aftercreditsstinger", "duringcreditsstinger", "woman director", "miniseries", "anime",
              "imax", "3d", "reboot", "spin off", "franchise", "live action and animation", "cult film", "blockbuster",
              "fight", "future", "near future", "aggressive", "allegory", "ambiguous", "amused", "angry", "anxious", "awestruck", "bold", "candid",
              "cautionary", "christianity", "complex", "critical", "defiant", "dramatic", "earnest", "excited", "hilarious", "intense", "introspective",
              "playful", "provocative", "suspenseful", "thoughtful", "tense", "absurd", "comforting", "philosophical", "inspirational"}


def shared_themes(session: Session, pairs: list[tuple[int, int]]) -> dict[int, list[str]]:
    """For each (title, favourite), up to three things both are about."""
    ids = {i for pair in pairs for i in pair}
    keywords = dict(session.execute(select(Movie.id, Movie.keywords).where(Movie.id.in_(ids))).all()) if ids else {}
    skip = lambda k: k in NOT_THEMES or k.startswith("based on") or any(c.isdigit() or c == "," for c in k)
    return {a: [k.split(" (")[0] for k in keywords[b] if k in set(keywords[a]) and not skip(k)][:3] for a, b in pairs}


def choices(index: Index, genre: str | None, languages: Iterable[str] | None, hidden_gems: bool, min_rating: float,
            max_runtime: int | None = None, only: set[int] | None = None) -> tuple[Counter, Counter, Counter, Counter]:
    """How many titles each genre, language, IMDb rating and length would give, with the other filters as they are."""
    genres, spoken, ratings, lengths = Counter(), Counter(), Counter(), Counter()
    for i, g, language, gem, rating, runtime in zip(index.ids.tolist(), index.genres, index.languages.tolist(), index.hidden_gem.tolist(),
                                                    index.ratings.tolist(), index.runtimes.tolist()):
        if hidden_gems and not gem or only is not None and i not in only:
            continue
        in_language, in_genre, rated = not languages or language in languages, not genre or genre in g, rating >= min_rating
        short = not max_runtime or 0 < runtime <= max_runtime
        if in_language and rated and short:
            genres.update(g)
        if in_genre and rated and short:
            spoken[language] += 1
        if in_genre and in_language and short:
            ratings[rating] += 1
        if in_genre and in_language and rated and runtime:
            lengths[runtime] += 1
    return genres, spoken, ratings, lengths


def _plain(text):
    """Letters and digits only, without accents, so that Spiderman finds Spider-Man and Amelie finds Amélie."""
    return func.regexp_replace(func.lower(func.unaccent(text)), "[^[:alnum:]]", "", "g")


def find_titles(session: Session, q: str, limit: int = 12) -> tuple[list[Movie], bool]:
    """Titles containing q, or if there are none, the most similar ones. The second value is True for those guesses."""
    plain = session.scalar(select(_plain(q)))
    match = Movie.title.icontains(q, autoescape=True)
    if plain:
        match = match | _plain(Movie.title).contains(plain, autoescape=True)
    exact = list(session.scalars(select(Movie).where(match).order_by(
        func.lower(Movie.title) != q.lower(), _plain(Movie.title) != plain, Movie.vote_count.desc()).limit(limit)))
    if exact or len(plain) < 4:  # too short to tell a typo from another word
        return exact, False
    # The whole title counts too, so that a short query is not matched to one word of a long title.
    title, typed = func.lower(func.unaccent(Movie.title)), func.lower(func.unaccent(q))
    likeness = func.greatest(func.similarity(typed, title), 0.9 * func.word_similarity(typed, title))
    return list(session.scalars(select(Movie).where(likeness >= ALIKE_ENOUGH).order_by(likeness.desc(), Movie.vote_count.desc()).limit(5))), True


def save_movies(session: Session, items: list[dict]) -> list[Movie]:
    """Insert or update films or series (one kind per call) by tmdb_id. A dict may carry `id` to update a specific row."""
    if not items:
        return []
    vectors = embeddings.embed([embeddings.movie_text(f["genres"], f["keywords"], f["overview"]) for f in items])
    tmdb_ids = [f["tmdb_id"] for f in items if f.get("tmdb_id")]
    existing = {m.tmdb_id: m for m in session.scalars(select(Movie).where(
        Movie.kind == items[0].get("kind", "film"), Movie.tmdb_id.in_(tmdb_ids)))}
    saved = []
    now = datetime.now(UTC)
    for fields, vector in zip(items, vectors):
        fields = dict(fields)
        row_id = fields.pop("id", None)
        movie = session.get(Movie, row_id) if row_id else existing.get(fields.get("tmdb_id"))
        if movie is None:
            movie = Movie()
            session.add(movie)
        for key, value in fields.items():
            setattr(movie, key, value)
        movie.embedding = vector
        movie.embedded_at = now
        saved.append(movie)
    session.commit()
    return saved


def seed(session: Session) -> int:
    """Load the built-in starter films, if the catalogue is empty."""
    if session.scalar(select(func.count(Movie.id))):
        return 0
    return len(save_movies(session, [{
        "title": m["title"], "year": m["year"], "overview": m["overview"], "runtime": m["runtime"],
        "language": m["languages"][0], "genres": m["genres"], "keywords": m["themes"], "moods": m["moods"],
        "quality": m["quality"], "hidden_gem": m["hidden_gem"],
    } for m in MOVIES]))
