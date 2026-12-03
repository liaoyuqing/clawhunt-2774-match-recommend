from __future__ import annotations

import os


def read_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc
    if value < 0:
        raise ValueError(f"{name} must be non-negative, got {value}")
    return value


DIRECTION_SCORE = read_int("MATCH_DIRECTION_SCORE", 60)
TAG_POINTS = read_int("MATCH_TAG_POINTS", 8)
TAG_SCORE_CAP = read_int("MATCH_TAG_SCORE_CAP", 32)
COMPLETENESS_SCORE = read_int("MATCH_COMPLETENESS_SCORE", 8)
MIN_REQUIRED_TAGS = read_int("MATCH_MIN_REQUIRED_TAGS", 2)
