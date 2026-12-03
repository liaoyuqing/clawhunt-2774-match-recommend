from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from sqlalchemy import delete, text  # noqa: E402

from app.config import load_settings  # noqa: E402
from app.db import build_engine, build_session_factory  # noqa: E402
from app.demo.scenario import build  # noqa: E402
from app.models import Company, Demand, MiniMessage, Recommendation, RecommendationEvent  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    args = argparse.ArgumentParser(description="Seed the synthetic match scenario.").parse_args(argv or [])
    settings = load_settings()
    engine = build_engine(settings)
    with build_session_factory(engine)() as session:
        if getattr(args, "reset", False):
            for model in (RecommendationEvent, MiniMessage, Recommendation, Demand, Company):
                session.execute(delete(model))
        scenario = build(session)
        session.commit()
    with engine.connect() as conn:
        counts = [
            conn.execute(text(f"select count(*) from {t}")).scalar_one()
            for t in ("companies", "demands", "recommendations")
        ]
    engine.dispose()
    print(f"{settings.db_schema} companies={counts[0]} demands={counts[1]} recs={counts[2]}")
    print(f"publisher={scenario.publisher_id} left={scenario.left_member_id}")
    print(f"matching={len(scenario.matching_ids)} non_matching={len(scenario.non_matching_ids)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
