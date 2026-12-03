"""Deterministic demand to supplier matcher with explicit exclusion rules."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.core.settings import (
    COMPLETENESS_SCORE,
    DIRECTION_SCORE,
    MIN_REQUIRED_TAGS,
    TAG_POINTS,
    TAG_SCORE_CAP,
)
from app.models import Company, Demand, Recommendation

EX_PUBLISHER = "publisher_self"
EX_SOFT_DELETED = "soft_deleted"
EX_LEFT_MEMBER = "left_member"
EX_TENANT = "tenant_mismatch"
EX_INCOMPLETE_CARD = "incomplete_capability_card"
EX_BELOW_MIN_SCORE = "below_min_score"


@dataclass(frozen=True)
class Scored:
    score: int
    reason: str
    overlap: tuple[str, ...]


@dataclass
class RefreshOutcome:
    candidates_scanned: int
    recommended: int
    created: int
    updated: int
    removed: int
    retained_approved: int
    min_score: int
    excluded: dict[str, int] = field(default_factory=dict)


def capability_card_complete(company: Company) -> bool:
    tags = [str(t).strip() for t in (company.capability_tags or []) if str(t).strip()]
    return (
        bool((company.capability_summary or "").strip())
        and len(tags) >= MIN_REQUIRED_TAGS
        and bool((company.contact_openid or "").strip())
    )


def score_company(demand: Demand, company: Company) -> Scored:
    need = {str(t).strip() for t in (demand.required_tags or []) if str(t).strip()}
    have = {str(t).strip() for t in (company.capability_tags or []) if str(t).strip()}
    overlap = tuple(sorted(need & have))
    direction = DIRECTION_SCORE if company.direction == demand.direction else 0
    tags = min(TAG_POINTS * len(overlap), TAG_SCORE_CAP)
    complete = COMPLETENESS_SCORE if capability_card_complete(company) else 0
    score = direction + tags + complete
    head = (
        f"方向匹配：{company.direction}"
        if direction
        else f"方向不匹配：{company.direction}（需求方向 {demand.direction}）"
    )
    detail = f"能力标签重合 {len(overlap)} 项：{'、'.join(overlap)}" if overlap else "能力标签无重合"
    tail = "能力卡完整" if complete else "能力卡不完整"
    return Scored(score=score, reason=f"{head}；{detail}；{tail}；综合得分 {score}", overlap=overlap)


def exclusion_reason(demand: Demand, company: Company, min_score: int) -> str | None:
    checks = (
        (company.id == demand.publisher_company_id, EX_PUBLISHER),
        (company.deleted_at is not None, EX_SOFT_DELETED),
        (company.membership_status != "active", EX_LEFT_MEMBER),
        (company.org_id != demand.org_id or company.site_id != demand.site_id, EX_TENANT),
        (not capability_card_complete(company), EX_INCOMPLETE_CARD),
        (score_company(demand, company).score < min_score, EX_BELOW_MIN_SCORE),
    )
    return next((code for hit, code in checks if hit), None)


def refresh_recommendations(session: Session, demand: Demand, settings: Settings) -> RefreshOutcome:
    """Recompute candidates for one demand and upsert pending recommendations."""
    companies = list(session.scalars(select(Company).where(Company.org_id == demand.org_id)).all())
    live = list(
        session.scalars(
            select(Recommendation).where(
                Recommendation.demand_id == demand.id,
                Recommendation.deleted_at.is_(None),
            )
        ).all()
    )
    existing = {rec.company_id: rec for rec in live}

    kept: dict[uuid.UUID, Scored] = {}
    excluded: dict[str, int] = {}
    for company in companies:
        code = exclusion_reason(demand, company, settings.min_score)
        if code is not None:
            excluded[code] = excluded.get(code, 0) + 1
            continue
        kept[company.id] = score_company(demand, company)

    now = datetime.now(UTC)
    created = updated = removed = retained = 0
    for company_id, scored in kept.items():
        rec = existing.get(company_id)
        if rec is None:
            session.add(
                Recommendation(
                    org_id=demand.org_id,
                    site_id=demand.site_id,
                    demand_id=demand.id,
                    company_id=company_id,
                    score=scored.score,
                    reason=scored.reason,
                    status="pending_review",
                )
            )
            created += 1
        elif rec.status == "pending_review":
            if rec.score != scored.score or rec.reason != scored.reason:
                rec.score = scored.score
                rec.reason = scored.reason
                updated += 1
        else:
            retained += 1

    for company_id, rec in existing.items():
        if company_id in kept:
            continue
        if rec.status == "pending_review":
            rec.deleted_at = now
            removed += 1
        else:
            retained += 1

    session.flush()
    return RefreshOutcome(
        candidates_scanned=len(companies),
        recommended=len(kept),
        created=created,
        updated=updated,
        removed=removed,
        retained_approved=retained,
        min_score=settings.min_score,
        excluded=excluded,
    )


def list_for_demand(
    session: Session, demand_id: uuid.UUID, org_id: uuid.UUID, status: str | None = None
) -> list[tuple[Recommendation, Company]]:
    """Live recommendations with their company, ordered by score desc then company name."""
    stmt = (
        select(Recommendation, Company)
        .join(Company, Company.id == Recommendation.company_id)
        .where(
            Recommendation.demand_id == demand_id,
            Recommendation.org_id == org_id,
            Recommendation.deleted_at.is_(None),
        )
        .order_by(Recommendation.score.desc(), Company.name.asc())
    )
    if status is not None:
        stmt = stmt.where(Recommendation.status == status)
    return [(rec, company) for rec, company in session.execute(stmt).all()]
