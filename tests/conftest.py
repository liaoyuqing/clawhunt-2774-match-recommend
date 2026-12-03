"""Fixtures: a migrated PostgreSQL schema, a scenario, an app and an HTTP client."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from app.config import Settings, load_settings, validate_schema
from app.db import build_engine, build_session_factory, quote_schema
from app.demo.scenario import Scenario, build
from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]
TEST_SCHEMA = validate_schema(os.environ.get("MATCH_TEST_SCHEMA", "match2774_test"))


@pytest.fixture(scope="session")
def test_settings() -> Settings:
    if not os.environ.get("MATCH_DB_URL", "").strip():
        pytest.exit("MATCH_DB_URL is not set; point it at the PostgreSQL 16 test database", returncode=2)
    os.environ["MATCH_DB_SCHEMA"] = TEST_SCHEMA
    return load_settings(db_schema=TEST_SCHEMA)


@pytest.fixture(scope="session")
def migrated_engine(test_settings: Settings) -> Iterator[Engine]:
    """Fresh empty schema built only by the Alembic migration."""
    engine = build_engine(test_settings)
    with engine.begin() as conn:
        conn.execute(text(f"DROP SCHEMA IF EXISTS {quote_schema(TEST_SCHEMA)} CASCADE"))
        conn.execute(text(f"CREATE SCHEMA {quote_schema(TEST_SCHEMA)}"))
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    command.upgrade(config, "head")
    yield engine
    with engine.begin() as conn:
        conn.execute(text(f"DROP SCHEMA IF EXISTS {quote_schema(TEST_SCHEMA)} CASCADE"))
    engine.dispose()


@pytest.fixture()
def session_factory(migrated_engine: Engine) -> sessionmaker[Session]:
    return build_session_factory(migrated_engine)


@pytest.fixture(autouse=True)
def clean_state(migrated_engine: Engine) -> None:
    """Every test starts from empty tables inside the migrated schema."""
    tables = (
        "recommendation_events",
        "mini_messages",
        "recommendations",
        "demands",
        "companies",
    )
    statement = "TRUNCATE TABLE " + ", ".join(f"{quote_schema(TEST_SCHEMA)}.{name}" for name in tables)
    with migrated_engine.begin() as conn:
        conn.execute(text(statement + " RESTART IDENTITY CASCADE"))


@pytest.fixture()
def db(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    session = session_factory()
    try:
        yield session
        session.commit()
    finally:
        session.close()


@pytest.fixture()
def scenario(db: Session) -> Scenario:
    built = build(db)
    db.commit()
    return built


@pytest.fixture(scope="session")
def app(test_settings: Settings) -> FastAPI:
    return create_app(test_settings)


@pytest.fixture()
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://match.local") as http:
        yield http
