"""Match, review and audit endpoints for the staff workbench."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_session, get_settings
from app.config import Settings
from app.models import Company, Recommendation
from app.schemas import (
    ApproveOut,
    ApproveRequest,
    EventOut,
    RecommendationListOut,
    RecommendationOut,
    RefreshOut,
    RejectRequest,
)
from app.security import Operator, require_org_id, require_staff
from app.services import matching, review

router = APIRouter(prefix="/api/match", tags=["match"])


def rec_out(recommendation: Recommendation, company: Company) -> RecommendationOut:
    return RecommendationOut(
        id=recommendation.id,
        demand_id=recommendation.demand_id,
        company_id=recommendation.company_id,
        company_name=company.name,
        score=recommendation.score,
        reason=recommendation.reason,
        status=recommendation.status,
        reject_reason=recommendation.reject_reason,
        reviewed_by=recommendation.reviewed_by,
        reviewed_at=recommendation.reviewed_at,
        notified_at=recommendation.notified_at,
        created_at=recommendation.created_at,
    )


def rows_out(rows: list[tuple[Recommendation, Company]]) -> list[RecommendationOut]:
    return [rec_out(recommendation, company) for recommendation, company in rows]


@router.post("/demands/{demand_id}/recommendations/refresh", response_model=RefreshOut)
def refresh_recommendations(
    demand_id: uuid.UUID,
    org_id: uuid.UUID = Depends(require_org_id),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> RefreshOut:
    demand = review.load_demand(session, demand_id, org_id)
    outcome = matching.refresh_recommendations(session, demand, settings)
    rows = matching.list_for_demand(session, demand.id, org_id)
    return RefreshOut(
        demand_id=demand.id,
        candidates_scanned=outcome.candidates_scanned,
        recommended=outcome.recommended,
        created=outcome.created,
        updated=outcome.updated,
        removed=outcome.removed,
        retained_approved=outcome.retained_approved,
        min_score=outcome.min_score,
        excluded=outcome.excluded,
        items=rows_out(rows),
    )


@router.get("/demands/{demand_id}/recommendations", response_model=RecommendationListOut)
def list_recommendations(
    demand_id: uuid.UUID,
    rec_status: str | None = Query(default=None, alias="status"),
    org_id: uuid.UUID = Depends(require_org_id),
    session: Session = Depends(get_session),
) -> RecommendationListOut:
    demand = review.load_demand(session, demand_id, org_id)
    rows = matching.list_for_demand(session, demand.id, org_id, rec_status)
    return RecommendationListOut(demand_id=demand.id, total=len(rows), items=rows_out(rows))


@router.post("/recommendations/approve", response_model=ApproveOut)
def approve_recommendations(
    payload: ApproveRequest = Body(...),
    org_id: uuid.UUID = Depends(require_org_id),
    operator: Operator = Depends(require_staff),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> ApproveOut:
    rows, messages = review.approve_many(session, payload.recommendation_ids, org_id, operator, settings)
    return ApproveOut(approved=len(rows), messages_created=messages, items=rows_out(rows))


@router.post("/recommendations/{recommendation_id}/approve", response_model=ApproveOut)
def approve_one(
    recommendation_id: uuid.UUID,
    org_id: uuid.UUID = Depends(require_org_id),
    operator: Operator = Depends(require_staff),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> ApproveOut:
    rows, messages = review.approve_many(session, [recommendation_id], org_id, operator, settings)
    return ApproveOut(approved=len(rows), messages_created=messages, items=rows_out(rows))


@router.post("/recommendations/{recommendation_id}/reject", response_model=RecommendationOut)
def reject_one(
    recommendation_id: uuid.UUID,
    payload: RejectRequest = Body(...),
    org_id: uuid.UUID = Depends(require_org_id),
    operator: Operator = Depends(require_staff),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> RecommendationOut:
    recommendation, company = review.reject_one(
        session, recommendation_id, org_id, payload.reason, operator, settings
    )
    return rec_out(recommendation, company)


@router.get("/recommendations/{recommendation_id}", response_model=RecommendationOut)
def get_recommendation(
    recommendation_id: uuid.UUID,
    org_id: uuid.UUID = Depends(require_org_id),
    session: Session = Depends(get_session),
) -> RecommendationOut:
    recommendation, company, _demand = review.load_recommendation(session, recommendation_id, org_id)
    return rec_out(recommendation, company)


@router.get("/recommendations/{recommendation_id}/events", response_model=list[EventOut])
def get_events(
    recommendation_id: uuid.UUID,
    org_id: uuid.UUID = Depends(require_org_id),
    session: Session = Depends(get_session),
) -> list[EventOut]:
    events = review.events_for(session, recommendation_id, org_id)
    return [EventOut.model_validate(event) for event in events]
