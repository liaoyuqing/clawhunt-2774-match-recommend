"""Runtime configuration read only from environment variables."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, replace

SCHEMA_PATTERN = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def validate_schema(name: str) -> str:
    """Return the schema name when it is safe to interpolate into SQL."""
    if not SCHEMA_PATTERN.match(name):
        raise ValueError(f"invalid schema name: {name!r}")
    return name


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings; every value comes from the environment."""

    db_url: str
    db_schema: str = "match2774"
    min_score: int = 60
    reject_reason_max_length: int = 500
    page_limit: int = 200

    def __post_init__(self) -> None:
        validate_schema(self.db_schema)
        if not 0 <= self.min_score <= 100:
            raise ValueError("min_score must be within 0..100")


def load_settings(**overrides: object) -> Settings:
    """Build settings from MATCH_* environment variables plus explicit overrides."""
    db_url = os.environ.get("MATCH_DB_URL", "").strip()
    if not db_url:
        raise RuntimeError(
            "MATCH_DB_URL is not set; export the PostgreSQL 16 DSN before starting "
            "the service or the test suite"
        )
    settings = Settings(
        db_url=db_url,
        db_schema=os.environ.get("MATCH_DB_SCHEMA", "match2774").strip(),
        min_score=int(os.environ.get("MATCH_MIN_SCORE", "60")),
    )
    if overrides:
        settings = replace(settings, **overrides)  # type: ignore[arg-type]
    return settings
