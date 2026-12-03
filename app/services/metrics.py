"""Adoption rate over the review pipeline."""

from __future__ import annotations

import uuid
from fractions import Fraction
from typing import TypedDict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Recommendation

FORMULA = "adopted / total, adopted = approved and notified, total = live recommendations"


class AdoptionRatePayload(TypedDict):
    org_id: uuid.UUID
    demand_id: uuid.UUID | None
    recommendation_total: int
    recommendation_adopted: int
    adoption_rate: float | None
    adoption_rate_fraction: str
    formula: str


def adoption_rate(
    session: Session, org_id: uuid.UUID, demand_id: uuid.UUID | None = None
) -> AdoptionRatePayload:
    conditions = [
        Recommendation.org_id == org_id,
        Recommendation.deleted_at.is_(None),
    ]
    if demand_id is not None:
        conditions.append(Recommendation.demand_id == demand_id)

    total = session.scalar(select(func.count()).select_from(Recommendation).where(*conditions)) or 0
    adopted = (
        session.scalar(
            select(func.count())
            .select_from(Recommendation)
            .where(
                *conditions,
                Recommendation.status == "approved",
                Recommendation.notified_at.is_not(None),
            )
        )
        or 0
    )

    if total == 0:
        rate: float | None = None
        fraction_text = "0/0"
    else:
        rate = round(adopted / total, 4)
        reduced = Fraction(adopted, total)
        fraction_text = f"{reduced.numerator}/{reduced.denominator}"

    return {
        "org_id": org_id,
        "demand_id": demand_id,
        "recommendation_total": total,
        "recommendation_adopted": adopted,
        "adoption_rate": rate,
        "adoption_rate_fraction": fraction_text,
        "formula": FORMULA,
    }
