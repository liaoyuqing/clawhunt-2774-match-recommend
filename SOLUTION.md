# 会员空间平台·闭环三：需求匹配推荐生成与员工复核推送（pid 2774）

## 一、核心实现代码
### 1.1 推荐生成 `app/services/matching.py`
```python
DIRECTION_SCORE, TAG_POINTS, TAG_SCORE_CAP, COMPLETENESS_SCORE, MIN_REQUIRED_TAGS = 60, 8, 32, 8, 2
EX = "publisher_self", "soft_deleted", "left_member"
EX += "tenant_mismatch", "incomplete_capability_card", "below_min_score"

def capability_card_complete(company):
    tags = [str(t).strip() for t in (company.capability_tags or []) if str(t).strip()]
    return bool((company.capability_summary or "").strip()) and len(tags) >= MIN_REQUIRED_TAGS and bool((company.contact_openid or "").strip())

def score_company(demand, company):
    need, have = ({str(t).strip() for t in (demand.required_tags or []) if str(t).strip()},
                  {str(t).strip() for t in (company.capability_tags or []) if str(t).strip()})
    overlap = tuple(sorted(need & have)); matched = company.direction == demand.direction
    complete = capability_card_complete(company); direction = DIRECTION_SCORE if matched else 0
    score = direction + min(TAG_POINTS * len(overlap), TAG_SCORE_CAP) + (COMPLETENESS_SCORE if complete else 0)
    parts = [f"方向匹配：{company.direction}" if matched else f"方向不匹配：{company.direction}",
             f"能力标签重合 {len(overlap)} 项：{'、'.join(overlap)}" if overlap else "能力标签无重合",
             "能力卡完整" if complete else "能力卡不完整", f"综合得分 {score}"]
    return Scored(score=score, reason="；".join(parts), overlap=overlap)

def exclusion_reason(demand, company, min_score):
    if company.id == demand.publisher_company_id: return EX_PUBLISHER
    if company.deleted_at is not None: return EX_SOFT_DELETED
    if company.membership_status != "active": return EX_LEFT_MEMBER
    if company.org_id != demand.org_id or company.site_id != demand.site_id: return EX_TENANT
    if not capability_card_complete(company): return EX_INCOMPLETE_CARD
    if score_company(demand, company).score < min_score: return EX_BELOW_MIN_SCORE
    return None

def refresh_recommendations(session, demand, settings):
    companies = list(session.scalars(select(Company).where(Company.org_id == demand.org_id)).all())
    existing = {r.company_id: r for r in session.scalars(select(Recommendation).where(
        Recommendation.demand_id == demand.id, Recommendation.deleted_at.is_(None))).all()}
    kept, excluded = {}, {}
    for company in companies:
        code = exclusion_reason(demand, company, settings.min_score)
        if code is not None: excluded[code] = excluded.get(code, 0) + 1
        else: kept[company.id] = score_company(demand, company)
    now, created, updated, removed, retained = datetime.now(UTC), 0, 0, 0, 0
    for cid, scored in kept.items():
        rec = existing.get(cid)
        if rec is None:
            session.add(Recommendation(org_id=demand.org_id, site_id=demand.site_id,
                demand_id=demand.id, company_id=cid, score=scored.score, reason=scored.reason,
                status="pending_review")); created += 1
        elif rec.status == "pending_review" and (rec.score, rec.reason) != (scored.score, scored.reason):
            rec.score, rec.reason = scored.score, scored.reason; updated += 1
        else: retained += 1
    for cid, rec in existing.items():
        if cid in kept: continue
        if rec.status == "pending_review": rec.deleted_at = now; removed += 1
        else: retained += 1
    session.flush()
    return RefreshOutcome(candidates_scanned=len(companies), recommended=len(kept),
        created=created, updated=updated, removed=removed, retained_approved=retained,
        min_score=settings.min_score, excluded=excluded)
```
### 1.2 推送（push.py）
```python
CHANNEL, BIZ_TYPE = "mini_message_center", "match_recommendation"

def deliver(session, recommendation, company, demand):
    existing = session.scalars(select(MiniMessage).where(MiniMessage.recommendation_id == recommendation.id,
        MiniMessage.deleted_at.is_(None))).first()
    if existing is not None: return existing
    contact = (company.contact_openid or "").strip()
    if not contact: return None
    title = f"需求推荐：{demand.title}"
    body = (f"贵司能力与需求《{demand.title}》（方向：{demand.direction}）匹配，匹配分 {recommendation.score}。"
            f"匹配理由：{recommendation.reason}")
    now = datetime.now(UTC)
    message = MiniMessage(org_id=recommendation.org_id, site_id=recommendation.site_id,
        company_id=company.id, recommendation_id=recommendation.id, demand_id=demand.id,
        contact_openid=contact, title=title, body=body, biz_type=BIZ_TYPE, channel=CHANNEL,
        status="sent", delivered_at=now)
    session.add(message); recommendation.notified_at = now; session.flush()
    return message
```

### 1.3 采纳率（metrics.py）
```python
def adoption_rate(session, org_id, demand_id=None):
    conditions = [Recommendation.org_id == org_id, Recommendation.deleted_at.is_(None)]
    if demand_id is not None: conditions.append(Recommendation.demand_id == demand_id)
    total = session.scalar(select(func.count()).select_from(Recommendation).where(*conditions)) or 0
    adopted = session.scalar(select(func.count()).select_from(Recommendation).where(*conditions,
        Recommendation.status == "approved", Recommendation.notified_at.is_not(None))) or 0
    rate, fraction_text = None, "0/0"
    if total:
        rate = round(adopted / total, 4)
        reduced = Fraction(adopted, total)
        fraction_text = f"{reduced.numerator}/{reduced.denominator}"
    return {"org_id": org_id, "demand_id": demand_id, "recommendation_total": total,
        "recommendation_adopted": adopted, "adoption_rate": rate,
        "adoption_rate_fraction": fraction_text, "formula": FORMULA}
```

## 二、4 条 AC 的测试原文（tests/，节选）
```python
# tests/test_ac1_exclusion.py
async def test_ac1_refresh_excludes_publisher_and_left_member(client, scenario):
    p = await refresh(client, scenario)
    assert p["excluded"] == {"publisher_self": 1, "left_member": 1, "below_min_score": 3}
    assert [i["score"] for i in p["items"]] == [100, 92, 84]

# tests/test_ac2_push.py
async def test_ac2_confirmed_two_companies_each_get_one_push(client, scenario, db):
    p = await refresh(client, scenario); h = staff_headers(scenario); ids = [i["id"] for i in p["items"]]
    assert [len((await company_messages(client, c, h))["items"]) for c in scenario.matching_ids] == [0, 0, 0]
    b = (await approve(client, ids[:2], h)).json()
    assert (b["approved"], b["messages_created"]) == (2, 2)
    assert db.scalar(select(func.count()).select_from(MiniMessage)) == 2

# tests/test_ac3_reject_reason.py
async def test_ac3_reject_reason_recorded(client, scenario):
    ids = [i["id"] for i in (await refresh(client, scenario))["items"]]; h = staff_headers(scenario)
    b = (await reject(client, ids[2], REASON, h)).json()
    assert (b["status"], b["reject_reason"], b["reviewed_by"]) == ("rejected", REASON, "staff-901")

# tests/test_ac4_adoption_rate.py
async def test_ac4_rate_equals_constructed_expectation(client, scenario):
    ids = [i["id"] for i in (await refresh(client, scenario))["items"]]; h = staff_headers(scenario)
    await approve(client, ids[:2], h); await reject(client, ids[2], "本期产能已满，不推送", h)
    r = await adoption_rate(client, scenario, h)
    assert (r["recommendation_total"], r["recommendation_adopted"], r["adoption_rate"], r["adoption_rate_fraction"]) == (3, 2, 0.6667, "2/3")
```

## 三、验收对照表
| AC | 做法 | 验证位置与输入 | 可数判据 | 边界补 3 条 | 反向对照 | 证据 |
|---|---|---|---|---|---|---|
| AC1 | 六规则按序排除并计 `excluded`，按分数降序 | refresh + `X-Org-Id` | `excluded={publisher_self:1,left_member:1,below_min_score:3}`、3 家、`[100,92,84]` | 缺摘要/软删除/异站点各 1 家 | 恢复会籍+改方向→5 家；阈值 30→2 家 | `03/07` 日志 |
| AC2 | 确认才 `deliver` 落库写 `notified_at`，只投一次 | approve 批量 2 条 | 前 3 家各 0；后 2 家各 1、第 3 家 0；库内 2 | 重复 409、非 staff 403、跨租户 404、回滚 | 刷新不重推（`created=0`） | 同上 |
| AC3 | 原因写 `reject_reason` 并落 `recommendation_events` | reject 带原因 | 详情/列表/事件同值，`status=rejected` | 空白 422、501 字 422、二次 409 | 通过后再驳回 409 留首因 | 同上 |
| AC4 | count 聚合 + `round(...,4)` + `Fraction` 约分 | adoption-rate | `total=3`、`adopted=2`、`0.6667`、`2/3` | 确认前 0.0；空域 `null`+`0/0`；跨租户 0 | 软删驳回项后 1.0；重复刷新分母不变 | 同上 |

## 四、交付物清单
- 用例：`tests/test_ac1_exclusion.py` 等 6 文件 30 例（7/6/6/6/3/2）。
- 造数 `app/demo/scenario.py` 的 `build` + `scripts/seed_candidates.py --reset`；报告 `scripts/report_ac_states.py`、`docs/checks/00..09`、`alembic/versions/0001_init_match_core.py`。
- 接口：refresh、列表、approve 批量/单条、reject、详情、events、`/api/mini/messages`、`/api/mini/companies/{id}/messages`、`adoption-rate`、`/health`。

## 五、Contract
### 5.1 依赖与运行环境
- Python 3.11.9、PostgreSQL 16；fastapi 0.115.6、SQLAlchemy 2.0.36、psycopg 3.2.3、alembic 1.14.0、pydantic 2.10.4、pytest 8.4.2、pytest-asyncio 1.5.0、httpx 0.27.2、mypy 1.11.2、ruff 0.17.6、build 1.6.1。
- `MATCH_DB_URL`（必填，PG16）、`MATCH_DB_SCHEMA`（默认 `match2774`）、`MATCH_MIN_SCORE`（默认 60）；口令只走环境变量。
### 5.2 逐条复现（建表→造数→测试）
1. `pip install -r requirements.txt -r requirements-dev.txt` → 0。
2. `python -m alembic upgrade head`（带 `MATCH_DB_URL`/`MATCH_DB_SCHEMA`）→ 0：`alembic/env.py:36` 调 `ensure_schema`，`app/db.py:32-34` 先 `CREATE SCHEMA IF NOT EXISTS`，`0001_init_match_core.py` 建 5 表 + 2 个部分唯一索引；`alembic current` = `0001_init_match_core (head)`。
3. `python scripts/seed_candidates.py --reset` → 0（8 家、1 条需求）。
4. `python -m pytest` → 0，`30 passed`（6 文件）；测试在 `tests/conftest.py:38-43` 对 `match2774_test` 建 schema 后 `upgrade head`。
5. `mypy app scripts tests` → 0（33 文件）；`ruff check .`、`ruff format --check .` → 0；`python -m build` → 0。
6. `python scripts/report_ac_states.py` → 0（17/17）。
### 5.3 实测
30 passed；mypy 33 文件 0 错；ruff 全过；wheel 19585 B、sdist 21752 B；17/17；tarball 38022 B、59 文件。

## 六、工程边界与专有坑
- 小程序侧为**替身**：消息中心是桩，推送实现为 `mini_messages` 落库 + `/api/mini/*` 读接口；`miniprogram-automator 0.13.0` 已装但本机未开开发者工具自动化端口，探针失败（`docs/checks/08-miniprogram-scope.log`，EXIT=2）。
- 外部通道未接，落库即 `status=sent`；空域 `null`+`0/0`。
- 坑：`refresh` 对已审只累加 `retained_approved`；`deliver` 先查再插并配 `uq_mini_messages_live_recommendation` 防重；`channel` 初版 varchar(16) 报 `StringDataRightTruncation`，已改 varchar(32)。
