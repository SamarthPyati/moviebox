from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = BACKEND_DIR.parent / "frontend" / "out"  # the built pages, made by start.sh


class Settings(BaseSettings):
    tmdb_api_key: str = ""
    database_url: str = "postgresql+psycopg://cinemood@127.0.0.1:5433/cinemood"
    frontend_origin: str = "http://localhost:3000"
    watch_region: str = "IN"
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")


settings = Settings()
