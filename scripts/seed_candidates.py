"""Seed one published demand plus eight synthetic candidate companies."""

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
from app.models import (  # noqa: E402
    Company,
    Demand,
    MiniMessage,
    Recommendation,
    RecommendationEvent,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed the synthetic match scenario.")
    parser.add_argument("--reset", action="store_true", help="delete existing rows in the schema first")
    args = parser.parse_args(argv)

    settings = load_settings()
    engine = build_engine(settings)
    factory = build_session_factory(engine)
    with factory() as session:
        if args.reset:
            for model in (RecommendationEvent, MiniMessage, Recommendation, Demand, Company):
                session.execute(delete(model))
        scenario = build(session)
        session.commit()
    with engine.connect() as conn:
        companies = conn.execute(text("select count(*) from companies")).scalar_one()
        demands = conn.execute(text("select count(*) from demands")).scalar_one()
        recommendations = conn.execute(text("select count(*) from recommendations")).scalar_one()
    engine.dispose()

    print(f"schema={settings.db_schema}")
    print(f"companies={companies} demands={demands} recommendations={recommendations}")
    print(f"org_id={scenario.org_id}")
    print(f"site_id={scenario.site_id}")
    print(f"demand_id={scenario.demand_id}")
    print(f"publisher_company_id={scenario.publisher_id}")
    print(f"left_member_company_id={scenario.left_member_id}")
    print("matching_company_ids=" + ",".join(str(cid) for cid in scenario.matching_ids))
    print("non_matching_company_ids=" + ",".join(str(cid) for cid in scenario.non_matching_ids))
    return 0


if __name__ == "__main__":
    sys.exit(main())
