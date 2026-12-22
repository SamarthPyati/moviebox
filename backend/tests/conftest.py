import os

# Must be set before app modules are imported: tests never touch the real database or TMDB.
os.environ["DATABASE_URL"] = "postgresql+psycopg://cinemood@127.0.0.1:5433/cinemood_test"
os.environ["TMDB_API_KEY"] = ""
os.environ["WATCH_REGION"] = "IN"

import pytest
from fastapi.testclient import TestClient

from app import embeddings
from app.db import SessionLocal, engine, init_db
from app.main import app
from app.models import Base
from app.service import seed


embeddings.IN_PROCESS = True


@pytest.fixture
def session():
    assert engine.url.database == "cinemood_test"
    init_db()
    Base.metadata.drop_all(engine)
    init_db()
    with SessionLocal() as s:
        seed(s)
        yield s


@pytest.fixture
def client(session):
    yield TestClient(app, base_url="http://testserver/api")
    app.dependency_overrides.clear()
