"""Drive the review flow end to end and print one line per acceptance check."""

from __future__ import annotations

import asyncio
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import httpx  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import text  # noqa: E402

from alembic import command  # noqa: E402
from app.config import load_settings, validate_schema
from app.db import build_engine, build_session_factory, quote_schema
from app.demo.scenario import Scenario, build
from app.main import create_app

CHECKS_SCHEMA = validate_schema(os.environ.get("MATCH_CHECKS_SCHEMA", "match2774_checks"))
REJECT_REASON = "本批次已有同类供应商，本次暂不推送"
ROWS: list[tuple[bool, str, str, str, str, str]] = []


def check(ac: str, item: str, expected: object, observed: object, evidence: str) -> None:
    ROWS.append((expected == observed, ac, item, repr(expected), repr(observed), evidence))


def prepare_schema() -> None:
    settings = load_settings()
    engine = build_engine(settings)
    with engine.begin() as conn:
        conn.execute(text(f"DROP SCHEMA IF EXISTS {quote_schema(settings.db_schema)} CASCADE"))
        conn.execute(text(f"CREATE SCHEMA {quote_schema(settings.db_schema)}"))
    engine.dispose()
    command.upgrade(Config(os.path.join(ROOT, "alembic.ini")), "head")


def seed() -> Scenario:
    settings = load_settings()
    engine = build_engine(settings)
    factory = build_session_factory(engine)
    with factory() as session:
        scenario = build(session)
        session.commit()
    engine.dispose()
    return scenario


async def drive() -> int:
    settings = load_settings()
    scenario = seed()
    app = create_app(settings)
    headers = {
        "X-Org-Id": str(scenario.org_id),
        "X-Operator-Id": "staff-checks-01",
        "X-Operator-Role": "staff",
    }
    demand_id = str(scenario.demand_id)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://checks.internal") as client:
        refresh = await client.post(
            f"/api/match/demands/{demand_id}/recommendations/refresh", headers=headers
        )
        assert refresh.status_code == 200, refresh.text
        payload = refresh.json()
        items = payload["items"]
        scores = [item["score"] for item in items]
        company_ids = [item["company_id"] for item in items]
        rec_ids = [item["id"] for item in items]

        check(
            "AC1",
            "excluded breakdown",
            {"publisher_self": 1, "left_member": 1, "below_min_score": 3},
            payload["excluded"],
            "docs/checks/07-ac-states.log",
        )
        check("AC1", "recommended count", 3, payload["recommended"], "docs/checks/07-ac-states.log")
        check("AC1", "scores descending", [100, 92, 84], scores, "docs/checks/07-ac-states.log")
        check(
            "AC1",
            "publisher and left member absent",
            [],
            [cid for cid in company_ids if cid in {str(scenario.publisher_id), str(scenario.left_member_id)}],
            "docs/checks/07-ac-states.log",
        )

        before = {}
        for company_id in scenario.matching_ids:
            listed = await client.get(
                f"/api/mini/companies/{company_id}/messages",
                headers={"X-Org-Id": str(scenario.org_id)},
            )
            before[str(company_id)] = listed.json()["total"]
        check(
            "AC2",
            "messages before staff confirmation",
            {str(cid): 0 for cid in scenario.matching_ids},
            before,
            "docs/checks/07-ac-states.log",
        )

        approved = await client.post(
            "/api/match/recommendations/approve",
            headers=headers,
            json={"recommendation_ids": rec_ids[:2]},
        )
        assert approved.status_code == 200, approved.text
        approve_payload = approved.json()
        check("AC2", "approved count", 2, approve_payload["approved"], "docs/checks/07-ac-states.log")
        check(
            "AC2",
            "messages created",
            2,
            approve_payload["messages_created"],
            "docs/checks/07-ac-states.log",
        )
        after = {}
        for company_id in scenario.matching_ids:
            listed = await client.get(
                f"/api/mini/companies/{company_id}/messages",
                headers={"X-Org-Id": str(scenario.org_id)},
            )
            after[str(company_id)] = listed.json()["total"]
        check(
            "AC2",
            "each confirmed company has one message",
            {
                str(scenario.matching_ids[0]): 1,
                str(scenario.matching_ids[1]): 1,
                str(scenario.matching_ids[2]): 0,
            },
            after,
            "docs/checks/07-ac-states.log",
        )

        rejected = await client.post(
            f"/api/match/recommendations/{rec_ids[2]}/reject",
            headers=headers,
            json={"reason": REJECT_REASON},
        )
        assert rejected.status_code == 200, rejected.text
        reject_payload = rejected.json()
        check(
            "AC3", "status after reject", "rejected", reject_payload["status"], "docs/checks/07-ac-states.log"
        )
        check(
            "AC3",
            "reject reason stored on detail",
            REJECT_REASON,
            reject_payload["reject_reason"],
            "docs/checks/07-ac-states.log",
        )
        detail = await client.get(
            f"/api/match/recommendations/{rec_ids[2]}", headers={"X-Org-Id": str(scenario.org_id)}
        )
        check(
            "AC3",
            "reject reason readable after reload",
            REJECT_REASON,
            detail.json()["reject_reason"],
            "docs/checks/07-ac-states.log",
        )
        listed = await client.get(
            f"/api/match/demands/{demand_id}/recommendations",
            headers={"X-Org-Id": str(scenario.org_id)},
        )
        listed_reason = [item["reject_reason"] for item in listed.json()["items"] if item["id"] == rec_ids[2]]
        check(
            "AC3",
            "reject reason visible in workbench list",
            [REJECT_REASON],
            listed_reason,
            "docs/checks/07-ac-states.log",
        )
        events = await client.get(
            f"/api/match/recommendations/{rec_ids[2]}/events",
            headers={"X-Org-Id": str(scenario.org_id)},
        )
        actions = [event["action"] for event in events.json()]
        check(
            "AC3",
            "reject audit event",
            "reject",
            actions[-1],
            "docs/checks/07-ac-states.log",
        )

        rate = await client.get(
            "/api/match/metrics/adoption-rate",
            headers={"X-Org-Id": str(scenario.org_id)},
            params={"demand_id": demand_id},
        )
        rate_payload = rate.json()
        check(
            "AC4",
            "recommendation_total",
            3,
            rate_payload["recommendation_total"],
            "docs/checks/07-ac-states.log",
        )
        check(
            "AC4",
            "recommendation_adopted",
            2,
            rate_payload["recommendation_adopted"],
            "docs/checks/07-ac-states.log",
        )
        check("AC4", "adoption_rate", 0.6667, rate_payload["adoption_rate"], "docs/checks/07-ac-states.log")
        check(
            "AC4",
            "adoption_rate_fraction",
            "2/3",
            rate_payload["adoption_rate_fraction"],
            "docs/checks/07-ac-states.log",
        )

    passed = sum(1 for row in ROWS if row[0])
    print("AC  | CHECK | EXPECTED | OBSERVED | RESULT")
    for ok, ac, item, expected, observed, _evidence in ROWS:
        print(f"{ac} | {item} | {expected} | {observed} | {'PASS' if ok else 'FAIL'}")
    print(f"RESULT: {passed}/{len(ROWS)} checks passed")
    return 0 if passed == len(ROWS) else 1


def main() -> int:
    os.environ["MATCH_DB_SCHEMA"] = CHECKS_SCHEMA
    prepare_schema()
    return asyncio.run(drive())


if __name__ == "__main__":
    sys.exit(main())
