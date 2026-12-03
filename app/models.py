"""SQLAlchemy 2 models. Every business table carries the shared column set."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Declarative base for the match service."""


class BusinessRecord:
    """Column set shared by every business table (soft delete included)."""

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
        nullable=False,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Company(BusinessRecord, Base):
    """Member company with a capability card. All rows are synthetic."""

    __tablename__ = "companies"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    direction: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    membership_status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    capability_summary: Mapped[str | None] = mapped_column(Text)
    capability_tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    contact_openid: Mapped[str | None] = mapped_column(String(64))
    contact_label: Mapped[str | None] = mapped_column(String(32))

    __table_args__ = (
        CheckConstraint(
            "membership_status in ('active','left')",
            name="ck_companies_membership_status",
        ),
    )


class Demand(BusinessRecord, Base):
    """Published demand waiting for supplier matching."""

    __tablename__ = "demands"

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    direction: Mapped[str] = mapped_column(String(64), nullable=False)
    required_tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    publisher_company_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("companies.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="published")
    budget_cents: Mapped[int | None] = mapped_column(Integer)


class Recommendation(BusinessRecord, Base):
    """One candidate produced by the matcher for one demand."""

    __tablename__ = "recommendations"

    demand_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("demands.id"), nullable=False)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("companies.id"), nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending_review")
    reviewed_by: Mapped[str | None] = mapped_column(String(64))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reject_reason: Mapped[str | None] = mapped_column(String(500))
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(
            "status in ('pending_review','approved','rejected')",
            name="ck_recommendations_status",
        ),
        Index(
            "uq_recommendations_live_pair",
            "demand_id",
            "company_id",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("ix_recommendations_demand_score", "demand_id", "score"),
    )


class MiniMessage(BusinessRecord, Base):
    """Message delivered to the member mini program message center."""

    __tablename__ = "mini_messages"

    company_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("companies.id"), nullable=False)
    recommendation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("recommendations.id"), nullable=False
    )
    demand_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("demands.id"), nullable=False)
    contact_openid: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    biz_type: Mapped[str] = mapped_column(String(32), nullable=False, default="match_recommendation")
    channel: Mapped[str] = mapped_column(String(32), nullable=False, default="db_stub")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="sent")
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index(
            "uq_mini_messages_live_recommendation",
            "recommendation_id",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )


class RecommendationEvent(BusinessRecord, Base):
    """Append only audit trail for review actions and pushes."""

    __tablename__ = "recommendation_events"

    recommendation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("recommendations.id"), nullable=False, index=True
    )
    action: Mapped[str] = mapped_column(String(24), nullable=False)
    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(16))
    to_status: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(
            "action in ('refresh','approve','reject','push')",
            name="ck_recommendation_events_action",
        ),
    )
