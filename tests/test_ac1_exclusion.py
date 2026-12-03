"""AC1: the publisher and an exited member never reach the recommendation list."""

from __future__ import annotations

from dataclasses import replace

from httpx import ASGITransport, AsyncClient
from sqlalchemy.orm import Session

from app.config import Settings
from app.demo.scenario import DIRECTION, add_candidate
from app.main import create_app
from app.models import Company
from tests.support import refresh

REFRESH_PATH = "/api/match/demands/{demand_id}/recommendations/refresh"


async def test_ac1_refresh_excludes_publisher_and_left_member(client: AsyncClient, scenario) -> None:
    payload = await refresh(client, scenario)

    assert payload["candidates_scanned"] == 8
    assert payload["recommended"] == 3
    assert payload["created"] == 3
    assert payload["excluded"] == {
        "publisher_self": 1,
        "left_member": 1,
        "below_min_score": 3,
    }

    company_ids = [item["company_id"] for item in payload["items"]]
    assert str(scenario.publisher_id) not in company_ids
    assert str(scenario.left_member_id) not in company_ids
    assert set(company_ids) == {str(company_id) for company_id in scenario.matching_ids}

    scores = [item["score"] for item in payload["items"]]
    assert scores == sorted(scores, reverse=True)
    assert scores == [100, 92, 84]
    for item in payload["items"]:
        assert item["reason"].startswith("方向匹配：智能制造")
        assert f"综合得分 {item['score']}" in item["reason"]
        assert item["status"] == "pending_review"


async def test_ac1_boundary_incomplete_capability_card_excluded(
    client: AsyncClient, scenario, db: Session
) -> None:
    extra = add_candidate(
        scenario,
        db,
        "company-09-incomplete",
        "演示企业九（能力卡缺摘要）",
        summary="",
    )
    db.commit()

    payload = await refresh(client, scenario)
    assert payload["candidates_scanned"] == 9
    assert payload["excluded"].get("incomplete_capability_card") == 1
    assert payload["recommended"] == 3
    assert str(extra.id) not in [item["company_id"] for item in payload["items"]]


async def test_ac1_boundary_soft_deleted_candidate_excluded(
    client: AsyncClient, scenario, db: Session
) -> None:
    gone = add_candidate(
        scenario,
        db,
        "company-10-deleted",
        "演示企业十（已注销）",
        deleted=True,
    )
    db.commit()

    payload = await refresh(client, scenario)
    assert payload["excluded"].get("soft_deleted") == 1
    assert str(gone.id) not in [item["company_id"] for item in payload["items"]]


async def test_ac1_boundary_other_site_candidate_excluded(client: AsyncClient, scenario, db: Session) -> None:
    remote = add_candidate(
        scenario,
        db,
        "company-11-other-site",
        "演示企业十一（异地站点）",
        site_id=scenario.other_site_id,
    )
    db.commit()

    payload = await refresh(client, scenario)
    assert payload["excluded"].get("tenant_mismatch") == 1
    assert str(remote.id) not in [item["company_id"] for item in payload["items"]]


async def test_ac1_boundary_foreign_org_header_is_not_visible(client: AsyncClient, scenario) -> None:
    response = await client.post(
        REFRESH_PATH.format(demand_id=scenario.demand_id),
        headers={"X-Org-Id": str(scenario.other_org_id)},
    )
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "demand_not_found"


async def test_ac1_boundary_missing_org_header_rejected(client: AsyncClient, scenario) -> None:
    response = await client.post(REFRESH_PATH.format(demand_id=scenario.demand_id))
    assert response.status_code == 401


async def test_ac1_reverse_control_exclusions_follow_state_not_fixture(
    client: AsyncClient, scenario, db: Session, test_settings: Settings
) -> None:
    first = await refresh(client, scenario)
    assert first["recommended"] == 3

    left_member = db.get(Company, scenario.left_member_id)
    assert left_member is not None
    left_member.membership_status = "active"
    flipped = db.get(Company, scenario.non_matching_ids[0])
    assert flipped is not None
    flipped.direction = DIRECTION
    db.commit()

    second = await refresh(client, scenario)
    assert second["recommended"] == 5
    assert second["created"] == 2
    ids = {item["company_id"] for item in second["items"]}
    assert str(scenario.left_member_id) in ids
    assert str(flipped.id) in ids
    assert str(scenario.publisher_id) not in ids

    relaxed = create_app(replace(test_settings, min_score=30))
    transport = ASGITransport(app=relaxed)
    async with AsyncClient(transport=transport, base_url="http://match.local") as relaxed_client:
        third = await refresh(relaxed_client, scenario)
    assert third["recommended"] == 5
    assert third["excluded"] == {"publisher_self": 1, "below_min_score": 2}
    assert str(scenario.publisher_id) not in {item["company_id"] for item in third["items"]}
