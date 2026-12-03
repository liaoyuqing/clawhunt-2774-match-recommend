"""Thin helpers that call the documented endpoints exactly once per assertion."""

from __future__ import annotations

import uuid
from typing import Any

from httpx import AsyncClient

from app.demo.scenario import Scenario


def staff_headers(scenario: Scenario, operator: str = "staff-901", role: str = "staff") -> dict[str, str]:
    return {
        "X-Org-Id": str(scenario.org_id),
        "X-Operator-Id": operator,
        "X-Operator-Role": role,
    }


def org_headers(scenario: Scenario) -> dict[str, str]:
    return {"X-Org-Id": str(scenario.org_id)}


async def refresh(
    client: AsyncClient, scenario: Scenario, headers: dict[str, str] | None = None
) -> dict[str, Any]:
    response = await client.post(
        f"/api/match/demands/{scenario.demand_id}/recommendations/refresh",
        headers=headers or staff_headers(scenario),
    )
    assert response.status_code == 200, response.text
    return dict(response.json())


async def approve(
    client: AsyncClient,
    recommendation_ids: list[uuid.UUID],
    headers: dict[str, str],
):
    return await client.post(
        "/api/match/recommendations/approve",
        json={"recommendation_ids": [str(rec_id) for rec_id in recommendation_ids]},
        headers=headers,
    )


async def reject(
    client: AsyncClient,
    recommendation_id: uuid.UUID,
    reason: str,
    headers: dict[str, str],
):
    return await client.post(
        f"/api/match/recommendations/{recommendation_id}/reject",
        json={"reason": reason},
        headers=headers,
    )


async def get_recommendation(client: AsyncClient, recommendation_id: uuid.UUID, headers: dict[str, str]):
    return await client.get(
        f"/api/match/recommendations/{recommendation_id}",
        headers=headers,
    )


async def list_recommendations(
    client: AsyncClient,
    scenario: Scenario,
    headers: dict[str, str],
    status: str | None = None,
) -> dict[str, Any]:
    params = {"status": status} if status else None
    response = await client.get(
        f"/api/match/demands/{scenario.demand_id}/recommendations",
        params=params,
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return dict(response.json())


async def company_messages(
    client: AsyncClient, company_id: uuid.UUID, headers: dict[str, str]
) -> dict[str, Any]:
    response = await client.get(
        f"/api/mini/companies/{company_id}/messages",
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return dict(response.json())


async def adoption_rate(
    client: AsyncClient,
    scenario: Scenario,
    headers: dict[str, str],
    demand_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    params = {"demand_id": str(demand_id)} if demand_id else None
    response = await client.get(
        "/api/match/metrics/adoption-rate",
        params=params,
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return dict(response.json())


def by_company(items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {item["company_id"]: item for item in items}
