"""Header based operator and tenant gate for the workbench endpoints."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import Header, HTTPException, status


@dataclass(frozen=True)
class Operator:
    """Staff member acting on a review decision."""

    operator_id: str
    role: str


def _parse_uuid(raw: str | None, header: str) -> uuid.UUID:
    if not raw:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "missing_org_scope", "message": f"{header} header is required"},
        )
    try:
        return uuid.UUID(raw)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "malformed_org_scope", "message": f"{header} must be a UUID"},
        ) from None


def require_org_id(x_org_id: str | None = Header(default=None, alias="X-Org-Id")) -> uuid.UUID:
    """Tenant scope taken from the workbench gateway header."""
    return _parse_uuid(x_org_id, "X-Org-Id")


def require_staff(
    x_operator_id: str | None = Header(default=None, alias="X-Operator-Id"),
    x_operator_role: str | None = Header(default=None, alias="X-Operator-Role"),
) -> Operator:
    """Only staff may confirm or reject recommendations."""
    if not x_operator_id or not x_operator_id.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "missing_operator", "message": "X-Operator-Id header is required"},
        )
    role = (x_operator_role or "").strip().lower()
    if role != "staff":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "operator_role_denied", "message": "staff role is required"},
        )
    return Operator(operator_id=x_operator_id.strip(), role=role)
