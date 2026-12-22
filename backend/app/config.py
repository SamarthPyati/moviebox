from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = BACKEND_DIR.parent / "frontend" / "out"  # the built pages, made by build.sh


class Settings(BaseSettings):
    tmdb_api_key: str = ""
    database_url: str = "postgresql+psycopg://moviebox@127.0.0.1:5433/moviebox"
    frontend_origin: str = "http://localhost:3000"
    watch_region: str = "IN"
    quit_after_minutes: float = 0  # quit once unused for this long; 0 for never. Set by the movietime command.
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")


settings = Settings()
