"""Import films from TMDB:

    python -m app.ingest --limit 3000                          a varied catalogue
    python -m app.ingest --languages hi kn ta --per-language 250   top up particular languages
    python -m app.ingest --series --limit 2000                 series
    python -m app.ingest --new                                 recent releases, which the app also does by itself once a week
    python -m app.ingest --audience                            what the same people enjoy, for titles imported before this was stored

Safe to stop and re-run: films already imported are skipped.
"""
import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from itertools import islice, zip_longest

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from . import embeddings
from .imdb import apply_ratings
from .db import SessionLocal, init_db
from .models import LibraryEntry, Movie
from .service import save_movies, seed
from .tmdb import TMDBClient, TMDBError, get_client, to_fields

WORKERS = 12
LANGUAGES = ["hi", "ta", "te", "ml", "kn", "bn", "mr", "ja", "ko", "fr", "es", "it", "de", "zh", "cn", "fa", "sv", "da", "pt", "ru"]

# (share of the import, discover filters)
BUCKETS = [
    (0.45, {"sort_by": "vote_count.desc"}),
    (0.25, {"sort_by": "vote_average.desc", "vote_count.gte": 200, "vote_count.lte": 2000}),
    *[(0.30 / len(LANGUAGES), {"sort_by": "vote_count.desc", "with_original_language": lang, "vote_count.gte": 30}) for lang in LANGUAGES],
]


def discover_ids(client: TMDBClient, limit: int, pool: ThreadPoolExecutor) -> list[int]:
    """Candidate ids, interleaved so that a small limit still gives a varied catalogue."""
    pages = [(params, page) for share, params in BUCKETS for page in range(1, min(500, int(limit * share / 20) + 2) + 1)]
    results = list(pool.map(lambda job: [m["id"] for m in client.discover(job[1], **job[0])], pages))
    by_bucket: dict[int, list[int]] = {}
    for (params, _), ids in zip(pages, results):
        by_bucket.setdefault(id(params), []).extend(ids)
    ordered = dict.fromkeys(i for group in zip_longest(*by_bucket.values()) for i in group if i is not None)
    return list(ordered)


def find_match(client: TMDBClient, title: str, year: int) -> int | None:
    """Same title, released within two years (TMDB often lists a later, wider release)."""
    hits = [
        h for h in client.search(title, year) + client.search(title)
        if h["title"].casefold() == title.casefold() and h.get("release_date")
        and abs(int(h["release_date"][:4]) - year) <= 2
    ]
    return max(hits, key=lambda h: h.get("vote_count", 0))["id"] if hits else None


INDIAN = "hi|ta|te|ml|kn|bn|mr|pa"
NOT_SERIES = "10763,10764,10766,10767"  # news, reality, soaps, talk shows


def run_series(client: TMDBClient, session: Session, limit: int) -> int:
    """Popular, acclaimed, Indian and other non-English series, taken in turn."""
    buckets = [
        {"sort_by": "vote_count.desc"},
        {"sort_by": "vote_count.desc", "with_original_language": INDIAN, "vote_count.gte": 3},
        {"sort_by": "vote_average.desc", "vote_count.gte": 80},
        {"sort_by": "vote_count.desc", "with_original_language": "ko|ja|es|fr|de|tr|it|da|sv|no|pt|zh"},
    ]
    have = imported_ids(session, "series")
    jobs = [(b, page) for b in range(len(buckets)) for page in range(1, limit // 20 // len(buckets) * 2 + 2)]
    with ThreadPoolExecutor(WORKERS) as pool:
        pages = list(pool.map(lambda j: client.discover(j[1], "series", without_genres=NOT_SERIES, **buckets[j[0]]), jobs))
        lists = [[m["id"] for (b, _), page in zip(jobs, pages) if b == n for m in page] for n in range(len(buckets))]
        ids = dict.fromkeys(i for group in zip_longest(*lists) for i in group if i is not None)
        return import_films(client, session, pool, [i for i in ids if i not in have][: max(0, limit - len(have))], "series")


def link_seed_films(session: Session, client: TMDBClient) -> None:
    """Upgrade the built-in films in place, so ratings already given to them are kept."""
    for movie in session.scalars(select(Movie).where(Movie.tmdb_id.is_(None))).all():
        tmdb_id = find_match(client, movie.title, movie.year)
        if tmdb_id is None:
            print(f"  no TMDB match for {movie.title} ({movie.year}); keeping the built-in version")
            continue
        imported = session.scalar(select(Movie).where(Movie.kind == "film", Movie.tmdb_id == tmdb_id))
        if imported is None:
            save_movies(session, [{**to_fields(client.details(tmdb_id)), "id": movie.id}])
            continue
        # Already imported separately: keep that copy and move any reactions over to it.
        for entry in session.scalars(select(LibraryEntry).where(LibraryEntry.movie_id == movie.id)).all():
            if session.get(LibraryEntry, (entry.user_id, imported.id)) is None:
                entry.movie_id = imported.id
        session.flush()
        session.delete(movie)
        session.commit()


def run(client: TMDBClient, session: Session, limit: int) -> int:
    seed(session)
    link_seed_films(session, client)
    have = imported_ids(session)
    with ThreadPoolExecutor(WORKERS) as pool:
        ids = [i for i in discover_ids(client, limit, pool) if i not in have]
        return import_films(client, session, pool, ids[: max(0, limit - len(have))])


def run_languages(client: TMDBClient, session: Session, languages: list[str], per_language: int) -> int:
    """The best-known films in each language. The low vote floor matters: few regional films reach 30 votes."""
    have = imported_ids(session)
    jobs = [(lang, page) for lang in languages for page in range(1, min(500, -(-per_language // 20)) + 1)]
    with ThreadPoolExecutor(WORKERS) as pool:
        pages = pool.map(lambda job: client.discover(job[1], with_original_language=job[0], sort_by="vote_count.desc", **{"vote_count.gte": 5}), jobs)
        ids = dict.fromkeys(m["id"] for page in pages for m in page)
        return import_films(client, session, pool, [i for i in ids if i not in have])


NEW_FOR = timedelta(days=365)  # long enough for a small film to gather votes and be noticed
NEW_PAGES = 5  # of 20, for each of the two lists
# (votes needed, votes needed by Indian titles, which get fewer), the names of the date filters, and other filters
NEW = {"film": (100, 5, "primary_release_date", {}), "series": (30, 3, "first_air_date", {"without_genres": NOT_SERIES})}


def run_new(client: TMDBClient, session: Session) -> int:
    """The most noticed releases of the past year. Only tops up kinds that were imported before."""
    today = datetime.now(UTC).date()
    added = 0
    for kind, (votes, indian_votes, date, extra) in NEW.items():
        have = imported_ids(session, kind)
        if not have:
            continue
        period = {f"{date}.gte": str(today - NEW_FOR), f"{date}.lte": str(today), "sort_by": "vote_count.desc", **extra}
        lists = [{**period, "vote_count.gte": votes}, {**period, "vote_count.gte": indian_votes, "with_original_language": INDIAN}]
        with ThreadPoolExecutor(4) as pool:
            pages = pool.map(lambda job: client.discover(job[1], kind, **job[0]), [(params, page) for params in lists for page in range(1, NEW_PAGES + 1)])
            ids = dict.fromkeys(m["id"] for page in pages for m in page)
            if todo := [i for i in ids if i not in have]:
                added += import_films(client, session, pool, todo, kind)
    return added


def imported_ids(session: Session, kind: str = "film") -> set[int]:
    return set(session.scalars(select(Movie.tmdb_id).where(Movie.kind == kind, Movie.tmdb_id.is_not(None))))


def import_films(client: TMDBClient, session: Session, pool: ThreadPoolExecutor, ids: list[int], kind: str = "film") -> int:
    def fetch(tmdb_id: int):
        try:
            return to_fields(client.details(tmdb_id, kind), kind)
        except TMDBError:
            return None

    added = failed = 0
    todo = iter(ids)
    while batch := list(islice(todo, 100)):
        films = list(pool.map(fetch, batch))
        failed += films.count(None)
        # Without an overview there is nothing meaningful to embed.
        added += len(save_movies(session, [f for f in films if f and f["overview"]]))
        print(f"  {added} imported", flush=True)
    apply_ratings(session)
    if failed:
        print(f"  {failed} could not be fetched; run again to retry them")
    return added


def fill_audience(client: TMDBClient, session: Session) -> int:
    todo = session.execute(select(Movie.id, Movie.tmdb_id, Movie.kind).where(Movie.related.is_(None), Movie.tmdb_id.is_not(None))).all()

    def fetch(row):
        try:
            return {"id": row.id, **client.audience(row.tmdb_id, row.kind)}
        except TMDBError:
            return None

    done, rows = 0, iter(todo)
    with ThreadPoolExecutor(WORKERS) as pool:
        while batch := list(islice(rows, 300)):
            found = [f for f in pool.map(fetch, batch) if f]
            if found:
                session.execute(update(Movie), found)
                session.commit()
            done += len(found)
            print(f"  {done} of {len(todo)}", flush=True)
    return done


def main() -> None:
    parser = argparse.ArgumentParser(description="Import films from TMDB")
    parser.add_argument("--limit", type=int, default=3000, help="target catalogue size")
    parser.add_argument("--series", action="store_true", help="import series instead of films")
    parser.add_argument("--new", action="store_true", help="add the most noticed films and series of the past year")
    parser.add_argument("--audience", action="store_true", help="only fetch what the same people enjoy, where missing; then restart the app")
    parser.add_argument("--languages", nargs="+", metavar="CODE", help="only top up these languages, such as hi kn ta")
    parser.add_argument("--per-language", type=int, default=250)
    args = parser.parse_args()
    client = get_client()
    if not client:
        sys.exit("Set TMDB_API_KEY in backend/.env first (free: https://www.themoviedb.org/settings/api)")
    embeddings.IN_PROCESS = True
    init_db()
    with SessionLocal() as session:
        try:
            if args.audience:
                print(f"Done: {fill_audience(client, session)} updated.")
                return
            if args.new:
                added = run_new(client, session)
            elif args.series:
                added = run_series(client, session, args.limit)
            else:
                added = run_languages(client, session, args.languages, args.per_language) if args.languages else run(client, session, args.limit)
            print(f"Done: {added} added.")
        except TMDBError as e:
            sys.exit(str(e))


if __name__ == "__main__":
    main()
