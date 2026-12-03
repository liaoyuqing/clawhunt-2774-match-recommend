"""Offline self-check: no database, no network, no developer tools.

Builds the eight candidates in memory, runs the pure exclusion/score functions
and the pure adoption-rate math, then asserts the same numbers the API tests use.
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.models import Base, Company, Demand, Recommendation  # noqa: E402
from app.services.matching import exclusion_reason, score_company  # noqa: E402
from app.services.metrics import adoption_rate, rate_of  # noqa: E402

NS = uuid.UUID("6f1d2c33-8a4b-5c6d-9e0f-1a2b3c4d5e6f")
DIRECTION = "智能制造"
TAGS = ("工业机器人集成", "MES实施", "设备联网", "智能产线改造", "数字孪生")
SETTINGS = SimpleNamespace(min_score=60)


def det(label: str) -> uuid.UUID:
    return uuid.uuid5(NS, label)


def company(
    label: str,
    direction: str,
    tags: tuple[str, ...],
    *,
    member: str = "active",
    summary: str = "产线集成与数字化改造",
    contact: str | None = None,
    org_id: uuid.UUID | None = None,
    site_id: uuid.UUID | None = None,
) -> Company:
    return Company(
        id=det(label),
        org_id=org_id or ORG,
        site_id=site_id or SITE,
        name=label,
        direction=direction,
        membership_status=member,
        capability_summary=summary,
        capability_tags=list(tags),
        contact_openid=contact if contact is not None else "openid-" + str(det(label)),
        contact_label="联系人" + label[-1],
    )


ORG = det("org")
SITE = det("site")
PUBLISHER = company("演示企业四", DIRECTION, TAGS[:3])

DEMAND = Demand(
    id=det("demand"),
    org_id=ORG,
    site_id=SITE,
    title="寻找智能制造方向的产线集成供应商",
    direction=DIRECTION,
    required_tags=list(TAGS),
    publisher_company_id=PUBLISHER.id,
    status="published",
    budget_cents=4_800_000,
)

CANDIDATES = [
    company("演示企业一", DIRECTION, TAGS[:4]),
    company("演示企业二", DIRECTION, TAGS[:3]),
    company("演示企业三", DIRECTION, TAGS[:2]),
    PUBLISHER,
    company("演示企业五", DIRECTION, TAGS[:3], member="left"),
    company("演示企业六", "新能源", ("储能系统", "光伏组件")),
    company("演示企业七", "生物医药", ("洁净车间", "GMP验证")),
    company("演示企业八", "现代物流", ("仓储机器人", "WMS实施")),
]


def main() -> int:
    excluded: dict[str, int] = {}
    kept: list[tuple[str, int]] = []
    for item in CANDIDATES:
        code = exclusion_reason(DEMAND, item, SETTINGS.min_score)
        if code is None:
            scored = score_company(DEMAND, item)
            kept.append((item.name, scored.score))
        else:
            excluded[code] = excluded.get(code, 0) + 1
    kept.sort(key=lambda pair: (-pair[1], pair[0]))

    print("candidates=8 excluded=" + str(dict(sorted(excluded.items()))))
    print("recommended=" + str([name for name, _ in kept]))

    assert excluded == {"below_min_score": 3, "left_member": 1, "publisher_self": 1}, excluded
    assert [score for _, score in kept] == [100, 92, 84], kept

    top = kept[0]
    assert top[0] == "演示企业一" and top[1] == 100, top
    assert score_company(DEMAND, CANDIDATES[0]).score == 100

    approved_notified, total = 2, 3
    rate, fraction_text = rate_of(approved_notified, total)
    print("adopted=2 total=3 rate=" + str(rate) + " fraction=" + fraction_text)
    assert (rate, fraction_text) == (0.6667, "2/3")

    print("empty_scope rate=" + str(rate_of(0, 0)[0]) + " fraction=" + rate_of(0, 0)[1])
    assert rate_of(0, 0) == (None, "0/0")
    assert rate_of(2, 2) == (1.0, "1/1")

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    now = __import__("datetime").datetime.now(__import__("datetime").UTC)
    with Session(engine) as session:
        for label in ("c1", "c2", "c3"):
            session.add(
                Company(
                    id=det(label),
                    org_id=ORG,
                    site_id=SITE,
                    name=label,
                    direction=DIRECTION,
                    membership_status="active",
                    capability_tags=list(TAGS[:2]),
                    capability_summary="s",
                    contact_openid="openid-" + label,
                )
            )
        session.add(
            Demand(
                id=det("d1"),
                org_id=ORG,
                site_id=SITE,
                title="t",
                direction=DIRECTION,
                required_tags=list(TAGS),
                publisher_company_id=det("c1"),
                status="published",
            )
        )
        session.add(
            Recommendation(
                id=det("r1"),
                org_id=ORG,
                site_id=SITE,
                demand_id=det("d1"),
                company_id=det("c1"),
                score=100,
                reason="r",
                status="approved",
                reviewed_by="staff",
                reviewed_at=now,
                notified_at=now,
            )
        )
        session.add(
            Recommendation(
                id=det("r2"),
                org_id=ORG,
                site_id=SITE,
                demand_id=det("d1"),
                company_id=det("c2"),
                score=90,
                reason="r",
                status="approved",
                reviewed_by="staff",
                reviewed_at=now,
            )
        )
        session.add(
            Recommendation(
                id=det("r3"),
                org_id=ORG,
                site_id=SITE,
                demand_id=det("d1"),
                company_id=det("c3"),
                score=80,
                reason="r",
                status="pending_review",
            )
        )
        session.commit()
        payload = adoption_rate(session, ORG, det("d1"))
        print(
            "sqlite_scope total="
            + str(payload["recommendation_total"])
            + " adopted="
            + str(payload["recommendation_adopted"])
            + " rate="
            + str(payload["adoption_rate"])
        )
        assert payload["recommendation_total"] == 3
        assert payload["recommendation_adopted"] == 1
        assert payload["adoption_rate"] == 0.3333
    print("RESULT: offline self-check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
