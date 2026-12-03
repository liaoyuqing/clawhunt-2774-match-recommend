"""One published demand and eight member companies, all synthetic."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models import Company, Demand

NS = uuid.UUID("6f1d2c33-8a4b-5c6d-9e0f-1a2b3c4d5e6f")

DIRECTION = "智能制造"
DEMAND_TITLE = "寻找智能制造方向的产线集成供应商"
REQUIRED_TAGS: tuple[str, ...] = (
    "工业机器人集成",
    "MES实施",
    "设备联网",
    "智能产线改造",
    "数字孪生",
)
BUDGET_CENTS = 4_800_000
DEFAULT_SUMMARY = "虚构能力卡摘要：智能制造方向的产线集成与设备联网能力。"


def det(label: str) -> uuid.UUID:
    """Stable identifier so every run produces the same synthetic rows."""
    return uuid.uuid5(NS, label)


@dataclass(frozen=True)
class Scenario:
    org_id: uuid.UUID
    other_org_id: uuid.UUID
    site_id: uuid.UUID
    other_site_id: uuid.UUID
    demand_id: uuid.UUID
    publisher_id: uuid.UUID
    matching_ids: tuple[uuid.UUID, ...]
    left_member_id: uuid.UUID
    non_matching_ids: tuple[uuid.UUID, ...]
    company_ids: tuple[uuid.UUID, ...]
    expected_scores: dict[uuid.UUID, int] = field(default_factory=dict)


def _company(
    key: str,
    org_id: uuid.UUID,
    site_id: uuid.UUID,
    name: str,
    direction: str,
    tags: tuple[str, ...],
    membership: str = "active",
    summary: str = DEFAULT_SUMMARY,
    contact: str | None = None,
    deleted: bool = False,
) -> Company:
    return Company(
        id=det(key),
        org_id=org_id,
        site_id=site_id,
        name=name,
        direction=direction,
        membership_status=membership,
        capability_summary=summary,
        capability_tags=list(tags),
        contact_openid=contact,
        contact_label="联系人（虚构）",
        deleted_at=datetime.now(UTC) if deleted else None,
    )


def build(session: Session) -> Scenario:
    """Insert eight candidates plus one published demand; caller commits."""
    org_id = det("org")
    other_org_id = det("org-other")
    site_id = det("site")
    other_site_id = det("site-other")

    publisher = _company(
        "company-04-publisher",
        org_id,
        site_id,
        "演示企业四（发布方）",
        DIRECTION,
        ("工业机器人集成", "MES实施"),
        contact="demo-openid-publisher",
    )
    company_one = _company(
        "company-01",
        org_id,
        site_id,
        "演示企业一（产线集成）",
        DIRECTION,
        ("工业机器人集成", "MES实施", "设备联网", "智能产线改造"),
        contact="demo-openid-1",
    )
    company_two = _company(
        "company-02",
        org_id,
        site_id,
        "演示企业二（机器人集成）",
        DIRECTION,
        ("工业机器人集成", "MES实施", "智能产线改造"),
        contact="demo-openid-2",
    )
    company_three = _company(
        "company-03",
        org_id,
        site_id,
        "演示企业三（设备联网）",
        DIRECTION,
        ("MES实施", "设备联网"),
        contact="demo-openid-3",
    )
    left_member = _company(
        "company-05-left",
        org_id,
        site_id,
        "演示企业五（已退会）",
        DIRECTION,
        ("工业机器人集成", "MES实施"),
        membership="left",
        contact="demo-openid-left",
    )
    company_six = _company(
        "company-06",
        org_id,
        site_id,
        "演示企业六（新能源）",
        "新能源",
        ("储能系统集成", "光伏EPC"),
        contact="demo-openid-6",
    )
    company_seven = _company(
        "company-07",
        org_id,
        site_id,
        "演示企业七（生物医药）",
        "生物医药",
        ("洁净厂房", "GMP咨询"),
        contact="demo-openid-7",
    )
    company_eight = _company(
        "company-08",
        org_id,
        site_id,
        "演示企业八（现代物流）",
        "现代物流",
        ("仓储自动化", "干线运输"),
        contact="demo-openid-8",
    )

    demand = Demand(
        id=det("demand-main"),
        org_id=org_id,
        site_id=site_id,
        title=DEMAND_TITLE,
        direction=DIRECTION,
        required_tags=list(REQUIRED_TAGS),
        publisher_company_id=publisher.id,
        status="published",
        budget_cents=BUDGET_CENTS,
    )

    session.add_all(
        [
            publisher,
            company_one,
            company_two,
            company_three,
            left_member,
            company_six,
            company_seven,
            company_eight,
            demand,
        ]
    )
    session.flush()

    return Scenario(
        org_id=org_id,
        other_org_id=other_org_id,
        site_id=site_id,
        other_site_id=other_site_id,
        demand_id=demand.id,
        publisher_id=publisher.id,
        matching_ids=(company_one.id, company_two.id, company_three.id),
        left_member_id=left_member.id,
        non_matching_ids=(company_six.id, company_seven.id, company_eight.id),
        company_ids=(
            company_one.id,
            company_two.id,
            company_three.id,
            publisher.id,
            left_member.id,
            company_six.id,
            company_seven.id,
            company_eight.id,
        ),
        expected_scores={company_one.id: 100, company_two.id: 92, company_three.id: 84},
    )


def add_candidate(
    scenario: Scenario,
    session: Session,
    key: str,
    name: str,
    direction: str = DIRECTION,
    tags: tuple[str, ...] = ("工业机器人集成", "MES实施"),
    membership: str = "active",
    contact: str | None = "demo-openid-extra",
    summary: str = DEFAULT_SUMMARY,
    deleted: bool = False,
    org_id: uuid.UUID | None = None,
    site_id: uuid.UUID | None = None,
) -> Company:
    """Insert one extra candidate for boundary scenarios."""
    company = _company(
        key,
        org_id if org_id is not None else scenario.org_id,
        site_id if site_id is not None else scenario.site_id,
        name,
        direction,
        tags,
        membership=membership,
        summary=summary,
        contact=contact,
        deleted=deleted,
    )
    session.add(company)
    session.flush()
    return company
