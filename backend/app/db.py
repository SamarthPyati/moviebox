from collections.abc import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from .config import settings
from .models import Base

engine = create_engine(settings.database_url, pool_pre_ping=True, pool_size=2, max_overflow=8)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def init_db() -> None:
    with engine.begin() as conn:
        for extension in ("vector", "pg_trgm", "unaccent"):  # the last two are for forgiving search, and come with Postgres
            conn.execute(text(f"create extension if not exists {extension}"))
    Base.metadata.create_all(engine)
    # create_all does not add columns to a table that already exists.
    with engine.begin() as conn:
        for column in (
            "imdb_id varchar", "imdb_rating double precision", "imdb_votes integer",
            "kind varchar not null default 'film'", "end_year integer", "seasons integer",
            "collection_id integer", "related integer[]", "providers_at timestamptz",
        ):
            conn.execute(text(f"alter table movies add column if not exists {column}"))
        conn.execute(text("alter table preferences add column if not exists services varchar[] not null default '{}'"))
        conn.execute(text("create unique index if not exists movies_kind_tmdb_key on movies (kind, tmdb_id)"))
        conn.execute(text("alter table movies drop constraint if exists movies_tmdb_id_key"))


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session
