"""AC4: the adoption rate endpoint returns the constructed expectation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from httpx import AsyncClient
from sqlalchemy.orm import Session

from app.demo.scenario import det
from app.models import Demand, Recommendation
from tests.support import adoption_rate, approve, refresh, reject, staff_headers


def _ids(payload: dict) -> list[uuid.UUID]:
    return [uuid.UUID(item["id"]) for item in payload["items"]]


async def test_ac4_rate_equals_constructed_expectation(client: AsyncClient, scenario) -> None:
    payload = await refresh(client, scenario)
    ids = _ids(payload)
    headers = staff_headers(scenario)

    approved = await approve(client, ids[:2], headers)
    assert approved.status_code == 200
    rejected = await reject(client, ids[2], "本期产能已满，不推送", headers)
    assert rejected.status_code == 200

    rate = await adoption_rate(client, scenario, headers)
    assert rate["recommendation_total"] == 3
    assert rate["recommendation_adopted"] == 2
    assert rate["adoption_rate"] == round(2 / 3, 4)
    assert rate["adoption_rate"] == 0.6667
    assert rate["adoption_rate_fraction"] == "2/3"

    scoped = await adoption_rate(client, scenario, headers, demand_id=scenario.demand_id)
    assert scoped["recommendation_total"] == 3
    assert scoped["recommendation_adopted"] == 2
    assert scoped["adoption_rate"] == 0.6667


async def test_ac4_boundary_pending_rows_lower_the_rate(client: AsyncClient, scenario) -> None:
    payload = await refresh(client, scenario)
    ids = _ids(payload)
    headers = staff_headers(scenario)

    before = await adoption_rate(client, scenario, headers)
    assert before["recommendation_total"] == 3
    assert before["recommendation_adopted"] == 0
    assert before["adoption_rate"] == 0.0

    approved = await approve(client, [ids[0]], headers)
    assert approved.status_code == 200
    after = await adoption_rate(client, scenario, headers)
    assert after["recommendation_adopted"] == 1
    assert after["adoption_rate"] == 0.3333
    assert after["adoption_rate_fraction"] == "1/3"


async def test_ac4_boundary_empty_scope_has_no_rate(client: AsyncClient, scenario, db: Session) -> None:
    empty_demand = Demand(
        id=det("demand-empty"),
        org_id=scenario.org_id,
        site_id=scenario.site_id,
        title="空需求（无候选企业，仅用于边界校验）",
        direction="海洋工程装备",
        required_tags=[],
        publisher_company_id=scenario.publisher_id,
        status="published",
    )
    db.add(empty_demand)
    db.commit()

    payload = await refresh(client, scenario)
    assert payload["recommended"] == 3
    empty_payload = await client.post(
        f"/api/match/demands/{empty_demand.id}/recommendations/refresh",
        headers=staff_headers(scenario),
    )
    assert empty_payload.status_code == 200
    assert empty_payload.json()["recommended"] == 0

    rate = await adoption_rate(client, scenario, staff_headers(scenario), demand_id=empty_demand.id)
    assert rate["recommendation_total"] == 0
    assert rate["recommendation_adopted"] == 0
    assert rate["adoption_rate"] is None
    assert rate["adoption_rate_fraction"] == "0/0"


async def test_ac4_boundary_org_scope_is_isolated(client: AsyncClient, scenario) -> None:
    payload = await refresh(client, scenario)
    ids = _ids(payload)
    headers = staff_headers(scenario)
    assert (await approve(client, ids[:2], headers)).status_code == 200

    foreign = await adoption_rate(
        client,
        scenario,
        {"X-Org-Id": str(scenario.other_org_id)},
    )
    assert foreign["recommendation_total"] == 0
    assert foreign["adoption_rate"] is None
    assert foreign["org_id"] == str(scenario.other_org_id)


async def test_ac4_reverse_control_soft_delete_leaves_the_denominator(
    client: AsyncClient, scenario, db: Session
) -> None:
    payload = await refresh(client, scenario)
    ids = _ids(payload)
    headers = staff_headers(scenario)
    assert (await approve(client, ids[:2], headers)).status_code == 200
    assert (await reject(client, ids[2], "本期产能已满，不推送", headers)).status_code == 200
    assert (await adoption_rate(client, scenario, headers))["adoption_rate"] == 0.6667

    soft_deleted = db.get(Recommendation, ids[2])
    assert soft_deleted is not None
    soft_deleted.deleted_at = datetime.now(UTC)
    db.commit()

    rate = await adoption_rate(client, scenario, headers)
    assert rate["recommendation_total"] == 2
    assert rate["recommendation_adopted"] == 2
    assert rate["adoption_rate"] == 1.0
    assert rate["adoption_rate_fraction"] == "1/1"


async def test_ac4_reverse_control_repeated_refresh_keeps_denominator(client: AsyncClient, scenario) -> None:
    first = await refresh(client, scenario)
    assert first["created"] == 3
    for _ in range(2):
        again = await refresh(client, scenario)
        assert again["created"] == 0
        assert again["recommended"] == 3

    rate = await adoption_rate(client, scenario, staff_headers(scenario))
    assert rate["recommendation_total"] == 3
    assert rate["recommendation_adopted"] == 0
