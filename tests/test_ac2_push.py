"""AC2: nothing is pushed before staff confirmation; two confirmations push twice."""

from __future__ import annotations

import uuid

from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.demo.scenario import DEMAND_TITLE
from app.models import MiniMessage
from tests.support import approve, company_messages, get_recommendation, refresh, staff_headers


def _ids(payload: dict) -> list[uuid.UUID]:
    return [uuid.UUID(item["id"]) for item in payload["items"]]


async def test_ac2_no_message_before_confirmation(client: AsyncClient, scenario) -> None:
    payload = await refresh(client, scenario)
    headers = staff_headers(scenario)

    for company_id in scenario.matching_ids:
        messages = await company_messages(client, company_id, headers)
        assert messages["total"] == 0
        assert messages["items"] == []

    all_messages = await client.get("/api/mini/messages", headers=headers)
    assert all_messages.status_code == 200
    assert all_messages.json()["total"] == 0
    assert len(payload["items"]) == 3


async def test_ac2_two_confirmed_companies_each_receive_one_push(
    client: AsyncClient, scenario, db: Session
) -> None:
    payload = await refresh(client, scenario)
    ids = _ids(payload)
    headers = staff_headers(scenario)

    response = await approve(client, ids[:2], headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["approved"] == 2
    assert body["messages_created"] == 2

    for index in range(2):
        rec_id = ids[index]
        company_id = uuid.UUID(payload["items"][index]["company_id"])
        messages = await company_messages(client, company_id, headers)
        assert messages["total"] == 1
        message = messages["items"][0]
        assert message["recommendation_id"] == str(rec_id)
        assert message["biz_type"] == "match_recommendation"
        assert message["channel"] == "mini_message_center"
        assert message["status"] == "sent"
        assert DEMAND_TITLE in message["body"]
        assert str(payload["items"][index]["score"]) in message["body"]

    third_company = uuid.UUID(payload["items"][2]["company_id"])
    assert (await company_messages(client, third_company, headers))["total"] == 0

    detail = await get_recommendation(client, ids[0], headers)
    assert detail.json()["status"] == "approved"
    assert detail.json()["notified_at"] is not None
    assert db.scalar(select(func.count()).select_from(MiniMessage)) == 2


async def test_ac2_boundary_reconfirm_conflicts_without_duplicate(
    client: AsyncClient, scenario, db: Session
) -> None:
    payload = await refresh(client, scenario)
    ids = _ids(payload)
    headers = staff_headers(scenario)
    first = await approve(client, [ids[0]], headers)
    assert first.status_code == 200

    again = await approve(client, [ids[0]], headers)
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "recommendation_already_reviewed"

    company_id = uuid.UUID(payload["items"][0]["company_id"])
    assert (await company_messages(client, company_id, headers))["total"] == 1
    assert db.scalar(select(func.count()).select_from(MiniMessage)) == 1


async def test_ac2_boundary_role_and_tenant_guard(client: AsyncClient, scenario) -> None:
    payload = await refresh(client, scenario)
    ids = _ids(payload)

    member = await approve(client, [ids[0]], staff_headers(scenario, role="member"))
    assert member.status_code == 403
    assert member.json()["detail"]["code"] == "operator_role_denied"

    anonymous = await approve(client, [ids[0]], {"X-Org-Id": str(scenario.org_id)})
    assert anonymous.status_code == 401
    assert anonymous.json()["detail"]["code"] == "missing_operator"

    foreign_headers = {
        "X-Org-Id": str(scenario.other_org_id),
        "X-Operator-Id": "staff-902",
        "X-Operator-Role": "staff",
    }
    foreign = await approve(client, [ids[0]], foreign_headers)
    assert foreign.status_code == 404


async def test_ac2_boundary_batch_confirmation_is_atomic(client: AsyncClient, scenario, db: Session) -> None:
    payload = await refresh(client, scenario)
    ids = _ids(payload)
    headers = staff_headers(scenario)
    first = await approve(client, [ids[0]], headers)
    assert first.status_code == 200

    conflicting = await approve(client, [ids[1], ids[0]], headers)
    assert conflicting.status_code == 409

    detail = await get_recommendation(client, ids[1], headers)
    assert detail.json()["status"] == "pending_review"
    assert detail.json()["notified_at"] is None
    company_id = uuid.UUID(payload["items"][1]["company_id"])
    assert (await company_messages(client, company_id, headers))["total"] == 0


async def test_ac2_reverse_control_refresh_does_not_repush(
    client: AsyncClient, scenario, db: Session
) -> None:
    payload = await refresh(client, scenario)
    ids = _ids(payload)
    headers = staff_headers(scenario)
    approved = await approve(client, ids[:2], headers)
    assert approved.status_code == 200

    again = await refresh(client, scenario)
    assert again["created"] == 0
    assert again["retained_approved"] == 2
    assert again["recommended"] == 3

    pending = [item for item in again["items"] if item["status"] == "pending_review"]
    assert len(pending) == 1
    pending_company = uuid.UUID(pending[0]["company_id"])
    assert (await company_messages(client, pending_company, headers))["total"] == 0
    assert db.scalar(select(func.count()).select_from(MiniMessage)) == 2
    for rec_id in ids[:2]:
        detail = await get_recommendation(client, rec_id, headers)
        assert detail.json()["status"] == "approved"
