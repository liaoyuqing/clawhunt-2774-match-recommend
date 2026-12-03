"""Mini program message center delivery for approved recommendations."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Company, Demand, MiniMessage, Recommendation

CHANNEL = "mini_message_center"
BIZ_TYPE = "match_recommendation"


def find_message(session: Session, recommendation_id: uuid.UUID) -> MiniMessage | None:
    return session.scalars(
        select(MiniMessage).where(
            MiniMessage.recommendation_id == recommendation_id,
            MiniMessage.deleted_at.is_(None),
        )
    ).first()


def build_content(demand: Demand, recommendation: Recommendation) -> tuple[str, str]:
    title = f"需求推荐：{demand.title}"
    body = (
        f"贵司能力与需求《{demand.title}》（方向：{demand.direction}）匹配，"
        f"匹配分 {recommendation.score}。匹配理由：{recommendation.reason}"
    )
    return title, body


def deliver(
    session: Session,
    recommendation: Recommendation,
    company: Company,
    demand: Demand,
) -> MiniMessage | None:
    """Create exactly one message per live recommendation; return None without a contact."""
    existing = find_message(session, recommendation.id)
    if existing is not None:
        return existing

    contact = (company.contact_openid or "").strip()
    if not contact:
        return None

    title, body = build_content(demand, recommendation)
    now = datetime.now(UTC)
    message = MiniMessage(
        org_id=recommendation.org_id,
        site_id=recommendation.site_id,
        company_id=company.id,
        recommendation_id=recommendation.id,
        demand_id=demand.id,
        contact_openid=contact,
        title=title,
        body=body,
        biz_type=BIZ_TYPE,
        channel=CHANNEL,
        status="sent",
        delivered_at=now,
    )
    session.add(message)
    recommendation.notified_at = now
    session.flush()
    return message
