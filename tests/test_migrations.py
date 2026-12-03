"""Migration hygiene: ORM parity and reversible CLI migrations."""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

from app.config import Settings, validate_schema
from app.db import build_engine
from app.models import Base

ROOT = Path(__file__).resolve().parents[1]
ROUNDTRIP_SCHEMA = validate_schema("match2774_roundtrip")


def test_orm_metadata_matches_migrated_schema(test_settings: Settings) -> None:
    # 独立 engine：search_path 只含被测 schema，避免把同库其他 schema 的表算成多余对象。
    engine = create_engine(
        test_settings.db_url,
        connect_args={"options": f"-csearch_path={test_settings.db_schema}"},
    )
    try:
        with engine.connect() as conn:
            context = MigrationContext.configure(conn, opts={"include_schemas": False})
            diff = compare_metadata(context, Base.metadata)
    finally:
        engine.dispose()

    assert diff == []


def test_cli_migrations_run_forward_and_back(test_settings: Settings) -> None:
    engine = build_engine(replace(test_settings, db_schema=ROUNDTRIP_SCHEMA))
    env = {**os.environ, "MATCH_DB_SCHEMA": ROUNDTRIP_SCHEMA}
    try:
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{ROUNDTRIP_SCHEMA}" CASCADE'))
            conn.execute(text(f'CREATE SCHEMA "{ROUNDTRIP_SCHEMA}"'))

        def run(*args: str) -> None:
            result = subprocess.run(
                [sys.executable, "-m", "alembic", *args],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            assert result.returncode == 0, result.stderr

        run("upgrade", "head")
        with engine.connect() as conn:
            tables = set(inspect(conn).get_table_names(schema=ROUNDTRIP_SCHEMA))
        assert {
            "companies",
            "demands",
            "recommendations",
            "mini_messages",
            "recommendation_events",
            "alembic_version",
        } <= tables

        run("downgrade", "base")
        with engine.connect() as conn:
            remaining = set(inspect(conn).get_table_names(schema=ROUNDTRIP_SCHEMA))
        assert remaining == {"alembic_version"}
    finally:
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{ROUNDTRIP_SCHEMA}" CASCADE'))
        engine.dispose()
