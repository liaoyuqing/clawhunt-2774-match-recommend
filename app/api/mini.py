"""Mini program message center reads (one member contact per call)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.models import MiniMessage
from app.schemas import MessageListOut, MiniMessageOut
from app.security import require_org_id

router = APIRouter(prefix="/api/mini", tags=["mini"])


def _query(
    session: Session,
    org_id: uuid.UUID,
    company_id: uuid.UUID | None = None,
    contact_openid: str | None = None,
    demand_id: uuid.UUID | None = None,
) -> MessageListOut:
    stmt = (
        select(MiniMessage)
        .where(
            MiniMessage.org_id == org_id,
            MiniMessage.deleted_at.is_(None),
        )
        .order_by(MiniMessage.created_at.desc())
    )
    if company_id is not None:
        stmt = stmt.where(MiniMessage.company_id == company_id)
    if contact_openid:
        stmt = stmt.where(MiniMessage.contact_openid == contact_openid)
    if demand_id is not None:
        stmt = stmt.where(MiniMessage.demand_id == demand_id)
    rows = list(session.scalars(stmt).all())
    return MessageListOut(
        total=len(rows),
        items=[MiniMessageOut.model_validate(row) for row in rows],
    )


@router.get("/messages", response_model=MessageListOut)
def list_messages(
    company_id: uuid.UUID | None = Query(default=None),
    contact_openid: str | None = Query(default=None),
    demand_id: uuid.UUID | None = Query(default=None),
    org_id: uuid.UUID = Depends(require_org_id),
    session: Session = Depends(get_session),
) -> MessageListOut:
    return _query(session, org_id, company_id, contact_openid, demand_id)


@router.get("/companies/{company_id}/messages", response_model=MessageListOut)
def list_company_messages(
    company_id: uuid.UUID,
    org_id: uuid.UUID = Depends(require_org_id),
    session: Session = Depends(get_session),
) -> MessageListOut:
    return _query(session, org_id, company_id=company_id)
