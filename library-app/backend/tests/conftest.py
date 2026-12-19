import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.auth as auth_mod
from app.db.base import Base, normalize_database_url
from app.db.sql_store import SqlStore
from app.settings import Settings
from main import create_app

SA = "sched@p.iam.gserviceaccount.com"
JOB_SECRET = "test-internal-job-secret"
TEST_DB_URL = normalize_database_url(os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://library:library_dev_password@127.0.0.1:5433/library_nav_test"))


def make_settings(**kw) -> Settings:
    base = dict(
        app_env="prod",
        college_domain="college.edu",
        cors_origins=["https://lib.college.edu"],
        jwt_secret="test-jwt-secret-at-least-32-bytes-long",
        internal_job_secret=JOB_SECRET,
    )
    base.update(kw)
    return Settings(**base)


def fake_auth(monkeypatch, claims) -> dict:
    """Any bearer token signs in as `claims` (a dict, or a function returning one for changing identities),
    for both the token and the account record. Returns the headers."""
    who = claims if callable(claims) else lambda: claims
    monkeypatch.setattr(auth_mod, "verify_token", lambda token, secret: dict(who()))
    monkeypatch.setattr(auth_mod, "load_account", lambda url, uid: dict(who()))
    return {"Authorization": "Bearer t"}


@pytest.fixture
def settings() -> Settings:
    return make_settings()


@pytest.fixture
def client(settings) -> TestClient:
    return TestClient(create_app(settings))


@pytest.fixture
def dev_client() -> TestClient:
    return TestClient(create_app(make_settings(app_env="dev")))


@pytest.fixture
def db():
    """A fresh schema in the test database (never any other database): (session factory, SqlStore)."""
    assert TEST_DB_URL.rsplit("/", 1)[-1].endswith("_test"), "refusing to wipe a database not named *_test"
    engine = create_engine(TEST_DB_URL, pool_pre_ping=True)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    try:
        yield sf, SqlStore(sf)
    finally:
        engine.dispose()
