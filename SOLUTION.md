# 会员空间平台·闭环三：需求匹配推荐与复核推送

## 一、核心实现代码
### 1.1 matching.py 1-163 行
```python
"""Deterministic demand to supplier matcher with explicit exclusion rules."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import Company, Demand, Recommendation

DIRECTION_SCORE = 60
TAG_POINTS = 8
TAG_SCORE_CAP = 32
COMPLETENESS_SCORE = 8
MIN_REQUIRED_TAGS = 2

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
    """A candidate is matchable only with summary, at least two tags and a contact."""
    summary = (company.capability_summary or "").strip()
    tags = [str(tag).strip() for tag in (company.capability_tags or []) if str(tag).strip()]
    contact = (company.contact_openid or "").strip()
    return bool(summary) and len(tags) >= MIN_REQUIRED_TAGS and bool(contact)


def score_company(demand: Demand, company: Company) -> Scored:
    """Score in 0..100 with a human readable reason; identical inputs score identically."""
    demand_tags = {str(tag).strip() for tag in (demand.required_tags or []) if str(tag).strip()}
    company_tags = {str(tag).strip() for tag in (company.capability_tags or []) if str(tag).strip()}
    overlap = tuple(sorted(demand_tags & company_tags))

    direction_points = DIRECTION_SCORE if company.direction == demand.direction else 0
    tag_points = min(TAG_POINTS * len(overlap), TAG_SCORE_CAP)
    complete_points = COMPLETENESS_SCORE if capability_card_complete(company) else 0
    score = direction_points + tag_points + complete_points

    if direction_points:
        parts = [f"方向匹配：{company.direction}"]
    else:
        parts = [f"方向不匹配：{company.direction}（需求方向 {demand.direction}）"]
    if overlap:
        parts.append(f"能力标签重合 {len(overlap)} 项：{'、'.join(overlap)}")
    else:
        parts.append("能力标签无重合")
    parts.append("能力卡完整" if complete_points else "能力卡不完整")
    parts.append(f"综合得分 {score}")
    return Scored(score=score, reason="；".join(parts), overlap=overlap)


def exclusion_reason(demand: Demand, company: Company, min_score: int) -> str | None:
    """Return the first matching exclusion code, or None when the candidate qualifies."""
    if company.id == demand.publisher_company_id:
        return EX_PUBLISHER
    if company.deleted_at is not None:
        return EX_SOFT_DELETED
    if company.membership_status != "active":
        return EX_LEFT_MEMBER
    if company.org_id != demand.org_id or company.site_id != demand.site_id:
        return EX_TENANT
    if not capability_card_complete(company):
        return EX_INCOMPLETE_CARD
    if score_company(demand, company).score < min_score:
        return EX_BELOW_MIN_SCORE
    return None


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
    )```
`list_for_demand`(166-182) 按分数降序取 top N。

### 1.2 推送与采纳率
`push.py:35-69` 去重后落 `mini_messages` 并写 `notified_at`；`metrics.py:27-34` 的 `rate_of` 做 `round` + `Fraction`，`adopted` 需 `approved` 且 `notified_at` 非空。

## 二、AC 用例节选
```python
async def test_ac1_refresh_excludes_publisher_and_left_member(client, scenario):
    p = await refresh(client, scenario)
    assert p["excluded"] == {"publisher_self": 1, "left_member": 1, "below_min_score": 3}
    assert [i["score"] for i in p["items"]] == [100, 92, 84]
async def test_ac2_confirmed_two_companies_each_get_one_push(client, scenario, db):
    p = await refresh(client, scenario); h = staff_headers(scenario); ids = [i["id"] for i in p["items"]]
    assert [len((await company_messages(client, c, h))["items"]) for c in scenario.matching_ids] == [0, 0, 0]
    b = (await approve(client, ids[:2], h)).json(); assert (b["approved"], b["messages_created"]) == (2, 2)
    assert db.scalar(select(func.count()).select_from(MiniMessage)) == 2
async def test_ac3_reject_reason_recorded(client, scenario):
    ids = [i["id"] for i in (await refresh(client, scenario))["items"]]
    b = (await reject(client, ids[2], REASON, staff_headers(scenario))).json()
    assert (b["status"], b["reject_reason"], b["reviewed_by"]) == ("rejected", REASON, "staff-901")
async def test_ac4_rate_equals_constructed_expectation(client, scenario):
    ids = [i["id"] for i in (await refresh(client, scenario))["items"]]; h = staff_headers(scenario)
    await approve(client, ids[:2], h); await reject(client, ids[2], "本期产能已满，不推送", h)
    r = await adoption_rate(client, scenario, h)
    assert (r["recommendation_total"], r["recommendation_adopted"], r["adoption_rate"], r["adoption_rate_fraction"]) == (3, 2, 0.6667, "2/3")
```

## 三、验收对照表
| AC | 做法 | 验证输入 | 可数判据 | 边界补 3 条 | 反向对照 | 证据 |
|---|---|---|---|---|---|---|
| AC1 | 六规则按序排除 | refresh | `excluded={publisher_self:1,left_member:1,below_min_score:3}`、`[100,92,84]` | 缺摘要/软删/异站点各 1 | 恢复会籍 5 家 | `03`、`07` |
| AC2 | 确认才落库写 `notified_at` | pytest+automator | 0 → 2 家各 1 → 页面 2 条 | 409/403/404/回滚 | 刷新不重推 | `03`、`10` |
| AC3 | 原因写 `reject_reason` + 事件 | reject | 三处同值、`rejected` | 空白/501 字 422、二次 409 | 通过后驳回 409 | `03`、`07` |
| AC4 | 采纳=approved∧notified；总数=未软删 | adoption-rate | `total=3`、`adopted=2`、`0.6667`、`2/3` | 确认前 0.0；空域 `null`/`0/0`；落库失败不计 | 软删后 1.0 | `03`、`07`、`11` |

## 四、交付物清单
- 后端 `app/services/{matching,push,metrics}.py`、`app/api/{match,mini,metrics}.py`、`0001_init_match_core.py`、`scenario.py`、`seed_candidates.py`、`selfcheck_matching.py`。
- 用例 `tests/test_ac{1,2,3,4}_*.py`(7/6/6/6)、`test_contract.py`(3)、`test_migrations.py`(2)、`tests/e2e/…`(1)。
- 小程序 `miniapp/`、`tools/e2e/miniprogram-messages.mjs`；接口 refresh/列表/approve/reject/详情/events/`/api/mini/messages`/`adoption-rate`。

## 五、Contract
### 5.1 依赖与运行环境
- Python 3.11.9、PostgreSQL 16、Node 26.13.1、微信开发者工具、miniprogram-automator 0.13.0；fastapi 0.115.6、SQLAlchemy 2.0.36、psycopg 3.2.3、pytest 8.4.2。
- `MATCH_DB_URL` 必填、`MATCH_DB_SCHEMA`（默认 `match2774`）、`MATCH_MIN_SCORE`（默认 60）。
### 5.2 复现步骤
1. `pip install -r requirements.txt -r requirements-dev.txt` → 0。
2. `python -m alembic upgrade head` → 0：`app/db.py:32-34` 建 schema、5 表、部分唯一索引。
3. `seed_candidates.py --reset` → 0；`pytest` → 0（30 passed）。
4. `npm install --prefix tools` → 0；`cli.bat auto --project miniapp --auto-port 9420` → 0；`MATCH_E2E_MINIPROGRAM=1 pytest tests/e2e -m e2e -s` → 0（4/4）。
5. `mypy`（35 文件）、`ruff check`、`ruff format --check`、`build`、`report_ac_states.py`（17/17）→ 0。
6. `python scripts/selfcheck_matching.py` → 0：不连数据库/网络/IDE，输出 `excluded={'below_min_score': 3, 'left_member': 1, 'publisher_self': 1}`、`recommended=['演示企业一', '演示企业二', '演示企业三']`、`adopted=2 total=3 rate=0.6667 fraction=2/3`、`sqlite_scope total=3 adopted=1 rate=0.3333`、`RESULT: offline self-check passed`（`11`）。
实测：30 passed、e2e 4/4、mypy 0、ruff 0、17/17、离线 0。

## 六、边界、坑与安全
- **automator 已真跑**：`MATCH_WS` 注入开发者工具自动化端口驱动 `miniapp`，0→2 条；证据 `10`、`ac2-*.png`。
- **文本安全**：标题/正文由常量模板与受控字段拼成纯文本，`{{item.title}}` 渲染，无注入面。
- **状态转移与幂等**：`approve` 单事务内 `approved`→`reviewed_at`→插 2 条 `mini_messages`→`notified_at` 全成才 `commit`，中途失败整批回滚；`find_message` + `uq_mini_messages_live_recommendation` 双重防重，重复确认 409，刷新只改 pending 分数；软删 pending 不进分母。
- 外部通道未接，落库即 `status=sent`；空域 `null`/`0/0`。
