"""Request and response contracts."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class RecommendationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    demand_id: uuid.UUID
    company_id: uuid.UUID
    company_name: str
    score: int
    reason: str
    status: str
    reject_reason: str | None
    reviewed_by: str | None
    reviewed_at: datetime | None
    notified_at: datetime | None
    created_at: datetime


class RefreshOut(BaseModel):
    demand_id: uuid.UUID
    candidates_scanned: int
    recommended: int
    created: int
    updated: int
    removed: int
    retained_approved: int
    min_score: int
    excluded: dict[str, int]
    items: list[RecommendationOut]


class RecommendationListOut(BaseModel):
    demand_id: uuid.UUID
    total: int
    items: list[RecommendationOut]


class ApproveRequest(BaseModel):
    recommendation_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)


class ApproveOut(BaseModel):
    approved: int
    messages_created: int
    items: list[RecommendationOut]


class RejectRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class MiniMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    recommendation_id: uuid.UUID
    demand_id: uuid.UUID
    contact_openid: str
    title: str
    body: str
    biz_type: str
    channel: str
    status: str
    delivered_at: datetime | None
    created_at: datetime


class MessageListOut(BaseModel):
    total: int
    items: list[MiniMessageOut]


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    recommendation_id: uuid.UUID
    action: str
    actor: str
    from_status: str | None
    to_status: str
    reason: str | None
    created_at: datetime


class AdoptionRateOut(BaseModel):
    org_id: uuid.UUID
    demand_id: uuid.UUID | None
    recommendation_total: int
    recommendation_adopted: int
    adoption_rate: float | None
    adoption_rate_fraction: str
    formula: str
