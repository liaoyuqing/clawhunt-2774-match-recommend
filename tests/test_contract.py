"""Contract checks: every documented path and field is really served."""

from __future__ import annotations

from httpx import AsyncClient

EXPECTED_PATHS = [
    "/api/match/demands/{demand_id}/recommendations/refresh",
    "/api/match/demands/{demand_id}/recommendations",
    "/api/match/recommendations/approve",
    "/api/match/recommendations/{recommendation_id}/approve",
    "/api/match/recommendations/{recommendation_id}/reject",
    "/api/match/recommendations/{recommendation_id}",
    "/api/match/recommendations/{recommendation_id}/events",
    "/api/match/metrics/adoption-rate",
    "/api/mini/messages",
    "/api/mini/companies/{company_id}/messages",
    "/health",
]


async def test_openapi_exposes_documented_paths(client: AsyncClient) -> None:
    response = await client.get("/openapi.json")
    assert response.status_code == 200
    spec = response.json()
    for path in EXPECTED_PATHS:
        assert path in spec["paths"], path


async def test_response_schemas_keep_the_documented_fields(client: AsyncClient) -> None:
    spec = (await client.get("/openapi.json")).json()
    schemas = spec["components"]["schemas"]

    refresh_fields = set(schemas["RefreshOut"]["properties"])
    assert {
        "candidates_scanned",
        "recommended",
        "created",
        "updated",
        "removed",
        "retained_approved",
        "min_score",
        "excluded",
        "items",
    } <= refresh_fields

    recommendation_fields = set(schemas["RecommendationOut"]["properties"])
    assert {
        "score",
        "reason",
        "status",
        "reject_reason",
        "reviewed_by",
        "reviewed_at",
        "notified_at",
        "company_name",
    } <= recommendation_fields

    message_fields = set(schemas["MiniMessageOut"]["properties"])
    assert {
        "recommendation_id",
        "company_id",
        "biz_type",
        "channel",
        "status",
        "delivered_at",
        "body",
    } <= message_fields

    metric_fields = set(schemas["AdoptionRateOut"]["properties"])
    assert {
        "recommendation_total",
        "recommendation_adopted",
        "adoption_rate",
        "adoption_rate_fraction",
        "formula",
    } <= metric_fields


async def test_health_reports_the_schema(client: AsyncClient) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["schema"] == "match2774_test"
