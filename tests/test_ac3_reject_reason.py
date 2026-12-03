"""AC3: the reject reason is stored on the recommendation and its audit trail."""

from __future__ import annotations

import uuid

from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Recommendation, RecommendationEvent
from tests.support import (
    approve,
    get_recommendation,
    list_recommendations,
    refresh,
    reject,
    staff_headers,
)

REASON = "方向匹配但当前产线排期已满，本期不推送"


def _ids(payload: dict) -> list[uuid.UUID]:
    return [uuid.UUID(item["id"]) for item in payload["items"]]


async def test_ac3_reject_reason_recorded(client: AsyncClient, scenario) -> None:
    payload = await refresh(client, scenario)
    ids = _ids(payload)
    headers = staff_headers(scenario)

    response = await reject(client, ids[2], REASON, headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "rejected"
    assert body["reject_reason"] == REASON
    assert body["reviewed_by"] == "staff-901"
    assert body["reviewed_at"] is not None
    assert body["notified_at"] is None

    detail = await get_recommendation(client, ids[2], headers)
    assert detail.json()["reject_reason"] == REASON

    rejected_list = await list_recommendations(client, scenario, headers, status="rejected")
    assert rejected_list["total"] == 1
    assert rejected_list["items"][0]["reject_reason"] == REASON

    events = await client.get(f"/api/match/recommendations/{ids[2]}/events", headers=headers)
    assert events.status_code == 200
    reject_events = [event for event in events.json() if event["action"] == "reject"]
    assert len(reject_events) == 1
    assert reject_events[0]["reason"] == REASON
    assert reject_events[0]["from_status"] == "pending_review"
    assert reject_events[0]["to_status"] == "rejected"


async def test_ac3_boundary_blank_reason_rejected(client: AsyncClient, scenario, db: Session) -> None:
    payload = await refresh(client, scenario)
    ids = _ids(payload)
    headers = staff_headers(scenario)

    for blank in ("", "   "):
        response = await reject(client, ids[2], blank, headers)
        assert response.status_code == 422

    stored = db.get(Recommendation, ids[2])
    assert stored is not None
    assert stored.status == "pending_review"
    assert stored.reject_reason is None
    assert stored.reviewed_by is None


async def test_ac3_boundary_reason_too_long_rejected(client: AsyncClient, scenario) -> None:
    payload = await refresh(client, scenario)
    ids = _ids(payload)
    response = await reject(client, ids[2], "长" * 501, staff_headers(scenario))
    assert response.status_code == 422


async def test_ac3_boundary_missing_reason_field_rejected(client: AsyncClient, scenario) -> None:
    payload = await refresh(client, scenario)
    ids = _ids(payload)
    response = await client.post(
        f"/api/match/recommendations/{ids[2]}/reject",
        json={},
        headers=staff_headers(scenario),
    )
    assert response.status_code == 422


async def test_ac3_boundary_second_reject_conflicts(client: AsyncClient, scenario, db: Session) -> None:
    payload = await refresh(client, scenario)
    ids = _ids(payload)
    headers = staff_headers(scenario)
    first = await reject(client, ids[2], REASON, headers)
    assert first.status_code == 200

    second = await reject(client, ids[2], "第二次驳回原因", headers)
    assert second.status_code == 409
    assert second.json()["detail"]["code"] == "recommendation_already_reviewed"

    detail = await get_recommendation(client, ids[2], headers)
    assert detail.json()["reject_reason"] == REASON
    stored = db.get(Recommendation, ids[2])
    assert stored is not None and stored.reject_reason == REASON

    reject_event_count = db.scalar(
        select(func.count())
        .select_from(RecommendationEvent)
        .where(
            RecommendationEvent.recommendation_id == ids[2],
            RecommendationEvent.action == "reject",
        )
    )
    assert reject_event_count == 1


async def test_ac3_reverse_control_approved_cannot_be_rejected(client: AsyncClient, scenario) -> None:
    payload = await refresh(client, scenario)
    ids = _ids(payload)
    headers = staff_headers(scenario)
    approved = await approve(client, [ids[0]], headers)
    assert approved.status_code == 200

    response = await reject(client, ids[0], "试图在通过后驳回", headers)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "recommendation_already_reviewed"

    detail = await get_recommendation(client, ids[0], headers)
    assert detail.json()["status"] == "approved"
    assert detail.json()["reject_reason"] is None
