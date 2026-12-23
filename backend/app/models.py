from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import ARRAY, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

EMBEDDING_DIM = 384

# Single-user for now. Rows are keyed by user so accounts can be added without a redesign.
LOCAL_USER = 1

# Bulky columns that lists never show. Read together, the first time one is used.
DETAIL = {"deferred": True, "deferred_group": "detail"}


class Base(DeclarativeBase):
    pass


class Movie(Base):
    """A film or a series."""

    __tablename__ = "movies"
    # TMDB numbers films and series separately, so the same id can mean one of each.
    __table_args__ = (Index("movies_kind_tmdb_key", "kind", "tmdb_id", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(default="film", server_default="film")  # film or series
    tmdb_id: Mapped[int | None]
    imdb_id: Mapped[str | None]
    imdb_rating: Mapped[float | None]
    imdb_votes: Mapped[int | None]
    title: Mapped[str] = mapped_column(index=True)
    year: Mapped[int | None]
    end_year: Mapped[int | None]  # series that have finished
    seasons: Mapped[int | None]
    overview: Mapped[str] = mapped_column(default="")
    tagline: Mapped[str] = mapped_column(default="")
    runtime: Mapped[int | None]
    language: Mapped[str] = mapped_column(default="en")
    genres: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    keywords: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, **DETAIL)
    moods: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    quality: Mapped[float] = mapped_column(default=0)
    vote_count: Mapped[int] = mapped_column(default=0)
    hidden_gem: Mapped[bool] = mapped_column(default=False)
    poster_path: Mapped[str | None]
    backdrop_path: Mapped[str | None]
    trailer_key: Mapped[str | None]
    directors: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    cast: Mapped[list[dict]] = mapped_column(JSONB, default=list, **DETAIL)
    providers: Mapped[dict] = mapped_column(JSONB, default=dict, **DETAIL)
    collection_id: Mapped[int | None]  # films in the same series, such as a trilogy, share one
    related: Mapped[list[int] | None] = mapped_column(ARRAY(Integer), **DETAIL)  # tmdb_ids enjoyed by the same audience; null until fetched
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    providers_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # providers may be newer than the rest
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM), deferred=True)
    embedded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LibraryEntry(Base):
    __tablename__ = "library"
    __table_args__ = (
        CheckConstraint("rating between 1 and 5", name="rating_range"),
        CheckConstraint("rating is null or watched", name="rating_needs_watched"),
    )

    user_id: Mapped[int] = mapped_column(primary_key=True)
    movie_id: Mapped[int] = mapped_column(ForeignKey("movies.id", ondelete="CASCADE"), primary_key=True)
    watchlist: Mapped[bool] = mapped_column(default=False)
    watched: Mapped[bool] = mapped_column(default=False)
    skipped: Mapped[bool] = mapped_column(default=False)
    rating: Mapped[int | None]
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Preferences(Base):
    __tablename__ = "preferences"

    user_id: Mapped[int] = mapped_column(primary_key=True)
    tastes: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    region: Mapped[str]
    services: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default="{}")  # streaming services the user has
