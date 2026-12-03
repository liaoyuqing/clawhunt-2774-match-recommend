"""Adoption rate metrics endpoint."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.schemas import AdoptionRateOut
from app.security import require_org_id
from app.services import metrics as metrics_service

router = APIRouter(prefix="/api/match", tags=["metrics"])


@router.get("/metrics/adoption-rate", response_model=AdoptionRateOut)
def adoption_rate(
    demand_id: uuid.UUID | None = Query(default=None),
    org_id: uuid.UUID = Depends(require_org_id),
    session: Session = Depends(get_session),
) -> AdoptionRateOut:
    payload = metrics_service.adoption_rate(session, org_id, demand_id)
    return AdoptionRateOut(**payload)
