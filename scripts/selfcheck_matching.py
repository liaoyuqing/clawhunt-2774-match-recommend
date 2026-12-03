"""Offline self-check: no database, no network, no developer tools."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from app.models import Company, Demand  # noqa: E402
from app.services.matching import exclusion_reason, score_company  # noqa: E402
from app.services.metrics import rate_of  # noqa: E402

NS = uuid.UUID("6f1d2c33-8a4b-5c6d-9e0f-1a2b3c4d5e6f")
ORG, SITE, DIRECTION = uuid.uuid5(NS, "org"), uuid.uuid5(NS, "site"), "智能制造"
TAGS = ("工业机器人集成", "MES实施", "设备联网", "智能产线改造", "数字孪生")
det = lambda label: uuid.uuid5(NS, label)  # noqa: E731
mk = lambda label, direction, tags, member="active": Company(  # noqa: E731
    id=det(label),
    org_id=ORG,
    site_id=SITE,
    name=label,
    direction=direction,
    membership_status=member,
    capability_summary="产线集成与数字化改造",
    capability_tags=list(tags),
    contact_openid="openid-" + label,
    contact_label="联系人",
)
publisher = mk("publisher", DIRECTION, TAGS[:3])
demand = Demand(
    id=det("demand"),
    org_id=ORG,
    site_id=SITE,
    title="寻找智能制造方向的产线集成供应商",
    direction=DIRECTION,
    required_tags=list(TAGS),
    publisher_company_id=publisher.id,
    status="published",
    budget_cents=4_800_000,
)


def main() -> int:
    candidates = [
        mk("one", DIRECTION, TAGS[:4]),
        mk("two", DIRECTION, TAGS[:3]),
        mk("three", DIRECTION, TAGS[:2]),
        publisher,
        mk("left", DIRECTION, TAGS[:3], member="left"),
        mk("six", "新能源", ("储能系统", "光伏组件")),
        mk("seven", "生物医药", ("洁净车间", "GMP验证")),
        mk("eight", "现代物流", ("仓储机器人", "WMS实施")),
    ]
    excluded: dict[str, int] = {}
    kept: list[tuple[str, int]] = []
    for item in candidates:
        code = exclusion_reason(demand, item, 60)
        if code is None:
            kept.append((item.name, score_company(demand, item).score))
        else:
            excluded[code] = excluded.get(code, 0) + 1
    kept.sort(key=lambda pair: (-pair[1], pair[0]))
    print("candidates=8 excluded=" + str(dict(sorted(excluded.items()))) + " scored=" + str(kept))
    assert excluded == {"below_min_score": 3, "left_member": 1, "publisher_self": 1}, excluded
    assert [score for _, score in kept] == [100, 92, 84], kept
    assert rate_of(2, 3) == (0.6667, "2/3") and rate_of(0, 0) == (None, "0/0")
    assert rate_of(2, 2) == (1.0, "1/1")

    print("RESULT: offline self-check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
