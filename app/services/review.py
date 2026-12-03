"""Staff review gate: approve pushes, reject records the reason."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import conflict, invalid, not_found
from app.models import Company, Demand, Recommendation, RecommendationEvent
from app.security import Operator
from app.services import push


def load_demand(session: Session, demand_id: uuid.UUID, org_id: uuid.UUID) -> Demand:
    demand = session.get(Demand, demand_id)
    if demand is None or demand.deleted_at is not None or demand.org_id != org_id:
        raise not_found("demand_not_found", "demand not found in this organization")
    return demand


def load_recommendation(
    session: Session, recommendation_id: uuid.UUID, org_id: uuid.UUID
) -> tuple[Recommendation, Company, Demand]:
    recommendation = session.get(Recommendation, recommendation_id)
    if recommendation is None or recommendation.deleted_at is not None or recommendation.org_id != org_id:
        raise not_found("recommendation_not_found", "recommendation not found in this organization")
    company = session.get(Company, recommendation.company_id)
    demand = session.get(Demand, recommendation.demand_id)
    if company is None or demand is None:
        raise not_found("recommendation_not_found", "recommendation references a missing record")
    return recommendation, company, demand


def _event(
    session: Session,
    recommendation: Recommendation,
    action: str,
    actor: str,
    from_status: str | None,
    to_status: str,
    reason: str | None,
) -> RecommendationEvent:
    event = RecommendationEvent(
        org_id=recommendation.org_id,
        site_id=recommendation.site_id,
        recommendation_id=recommendation.id,
        action=action,
        actor=actor,
        from_status=from_status,
        to_status=to_status,
        reason=reason,
    )
    session.add(event)
    return event


def approve_many(
    session: Session,
    recommendation_ids: list[uuid.UUID],
    org_id: uuid.UUID,
    operator: Operator,
    settings: Settings,
) -> tuple[list[tuple[Recommendation, Company]], int]:
    """Approve the selected recommendations atomically; return rows and message count."""
    if len(set(recommendation_ids)) != len(recommendation_ids):
        raise invalid("duplicate_recommendation_id", "recommendation_ids must be unique")

    now = datetime.now(UTC)
    approved: list[tuple[Recommendation, Company]] = []
    messages = 0
    for recommendation_id in recommendation_ids:
        recommendation, company, demand = load_recommendation(session, recommendation_id, org_id)
        if recommendation.status != "pending_review":
            raise conflict(
                "recommendation_already_reviewed",
                f"recommendation is already {recommendation.status}",
            )
        previous = recommendation.status
        recommendation.status = "approved"
        recommendation.reviewed_by = operator.operator_id
        recommendation.reviewed_at = now
        recommendation.reject_reason = None
        message = push.deliver(session, recommendation, company, demand)
        _event(
            session,
            recommendation,
            "approve",
            operator.operator_id,
            previous,
            "approved",
            None,
        )
        if message is not None:
            messages += 1
            _event(
                session,
                recommendation,
                "push",
                operator.operator_id,
                "approved",
                "approved",
                f"mini_message_id={message.id}",
            )
        approved.append((recommendation, company))

    session.flush()
    return approved, messages


def reject_one(
    session: Session,
    recommendation_id: uuid.UUID,
    org_id: uuid.UUID,
    reason: str,
    operator: Operator,
    settings: Settings,
) -> tuple[Recommendation, Company]:
    recommendation, company, _demand = load_recommendation(session, recommendation_id, org_id)
    if recommendation.status != "pending_review":
        raise conflict(
            "recommendation_already_reviewed",
            f"recommendation is already {recommendation.status}",
        )
    text = (reason or "").strip()
    if not text:
        raise invalid("invalid_reject_reason", "reject reason must not be blank")
    if len(text) > settings.reject_reason_max_length:
        raise invalid(
            "invalid_reject_reason",
            f"reject reason must be at most {settings.reject_reason_max_length} characters",
        )

    previous = recommendation.status
    recommendation.status = "rejected"
    recommendation.reject_reason = text
    recommendation.reviewed_by = operator.operator_id
    recommendation.reviewed_at = datetime.now(UTC)
    _event(session, recommendation, "reject", operator.operator_id, previous, "rejected", text)
    session.flush()
    return recommendation, company


def events_for(
    session: Session, recommendation_id: uuid.UUID, org_id: uuid.UUID
) -> list[RecommendationEvent]:
    load_recommendation(session, recommendation_id, org_id)
    rows = session.scalars(
        select(RecommendationEvent)
        .where(
            RecommendationEvent.recommendation_id == recommendation_id,
            RecommendationEvent.org_id == org_id,
        )
        .order_by(RecommendationEvent.created_at.asc())
    ).all()
    return list(rows)
