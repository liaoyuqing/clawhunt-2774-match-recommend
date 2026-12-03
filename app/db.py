"""Engine and session helpers bound to one PostgreSQL schema."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import SCHEMA_PATTERN, Settings


def quote_schema(schema: str) -> str:
    if not SCHEMA_PATTERN.match(schema):
        raise ValueError(f"invalid schema name: {schema!r}")
    return '"' + schema + '"'


def build_engine(settings: Settings) -> Engine:
    connect_args: dict[str, object] = {"connect_timeout": 15}
    if settings.db_url.startswith("postgresql"):
        connect_args["options"] = f"-csearch_path={settings.db_schema},public"
    return create_engine(
        settings.db_url,
        pool_pre_ping=True,
        future=True,
        connect_args=connect_args,
    )


def ensure_schema(engine: Engine, schema: str) -> None:
    with engine.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {quote_schema(schema)}"))


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
