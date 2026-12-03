# 会员空间平台·闭环三：匹配推荐与复核推送

## 一、阈值全部来自环境变量（app/core/settings.py）
```python
from __future__ import annotations

import os


def read_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc
    if value < 0:
        raise ValueError(f"{name} must be non-negative, got {value}")
    return value


DIRECTION_SCORE = read_int("MATCH_DIRECTION_SCORE", 60)
TAG_POINTS = read_int("MATCH_TAG_POINTS", 8)
TAG_SCORE_CAP = read_int("MATCH_TAG_SCORE_CAP", 32)
COMPLETENESS_SCORE = read_int("MATCH_COMPLETENESS_SCORE", 8)
MIN_REQUIRED_TAGS = read_int("MATCH_MIN_REQUIRED_TAGS", 2)
```

## 二、schema 名先校验再拼 SQL（app/config.py）
```python
SCHEMA_PATTERN = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def validate_schema(name: str) -> str:
    """Return the schema name when it is safe to interpolate into SQL."""
    if not SCHEMA_PATTERN.match(name):
        raise ValueError(f"invalid schema name: {name!r}")
    return name
```
`app/db.py` 的 quote_schema 复用 validate_schema；tests/conftest.py、tests/e2e、report_ac_states.py 在拼 DROP/CREATE 前都先过它。

## 三、匹配核心：评分与六条排除规则（app/services/matching.py）
```python
def score_company(demand: Demand, company: Company) -> Scored:
    need = {str(t).strip() for t in (demand.required_tags or []) if str(t).strip()}
    have = {str(t).strip() for t in (company.capability_tags or []) if str(t).strip()}
    overlap = tuple(sorted(need & have))
    direction = DIRECTION_SCORE if company.direction == demand.direction else 0
    tags = min(TAG_POINTS * len(overlap), TAG_SCORE_CAP)
    complete = COMPLETENESS_SCORE if capability_card_complete(company) else 0
    score = direction + tags + complete
    head = (
        f"方向匹配：{company.direction}"
        if direction
        else f"方向不匹配：{company.direction}（需求方向 {demand.direction}）"
    )
    detail = f"能力标签重合 {len(overlap)} 项：{'、'.join(overlap)}" if overlap else "能力标签无重合"
    tail = "能力卡完整" if complete else "能力卡不完整"
    return Scored(score=score, reason=f"{head}；{detail}；{tail}；综合得分 {score}", overlap=overlap)


def exclusion_reason(demand: Demand, company: Company, min_score: int) -> str | None:
    checks = (
        (company.id == demand.publisher_company_id, EX_PUBLISHER),
        (company.deleted_at is not None, EX_SOFT_DELETED),
        (company.membership_status != "active", EX_LEFT_MEMBER),
        (company.org_id != demand.org_id or company.site_id != demand.site_id, EX_TENANT),
        (not capability_card_complete(company), EX_INCOMPLETE_CARD),
        (score_company(demand, company).score < min_score, EX_BELOW_MIN_SCORE),
    )
    return next((code for hit, code in checks if hit), None)
```
top N 由同文件 list_for_demand 按 score desc, Company.name asc 取。

## 四、8 家候选构造（app/demo/scenario.py build 内）
```python
    rows = (
        (
            "发布方",
            "演示企业四（发布方）",
            DIRECTION,
            ("工业机器人集成", "MES实施"),
            "active",
            "demo-openid-publisher",
        ),
        (
            "一",
            "演示企业一（产线集成）",
            DIRECTION,
            ("工业机器人集成", "MES实施", "设备联网", "智能产线改造"),
            "active",
            "demo-openid-1",
        ),
        (
            "二",
            "演示企业二（机器人集成）",
            DIRECTION,
            ("工业机器人集成", "MES实施", "智能产线改造"),
            "active",
            "demo-openid-2",
        ),
        ("三", "演示企业三（设备联网）", DIRECTION, ("MES实施", "设备联网"), "active", "demo-openid-3"),
        (
            "退会",
            "演示企业五（已退会）",
            DIRECTION,
            ("工业机器人集成", "MES实施"),
            "left",
            "demo-openid-left",
        ),
        ("六", "演示企业六（新能源）", "新能源", ("储能系统集成", "光伏EPC"), "active", "demo-openid-6"),
        ("七", "演示企业七（生物医药）", "生物医药", ("洁净厂房", "GMP咨询"), "active", "demo-openid-7"),
        ("八", "演示企业八（现代物流）", "现代物流", ("仓储自动化", "干线运输"), "active", "demo-openid-8"),
    )
    firms = {
        key: _company(
            "company-" + key, org_id, site_id, name, direction, tags, membership=member, contact=contact
        )
        for key, name, direction, tags, member, contact in rows
    }
```
其后用 _company 建 Company、建 1 条已上架需求、add_all + flush，返回 Scenario（matching_ids/left_member_id/expected_scores 100/92/84）。

## 五、离线自检（scripts/selfcheck_matching.py 头部）
```python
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
```
main() 内依次断言 excluded={below_min_score:3,left_member:1,publisher_self:1}、分数 [100,92,84]、rate_of(2,3)==(0.6667,"2/3")、rate_of(0,0)==(None,"0/0")，末行 RESULT: offline self-check passed。

## 六、小程序消息中心 automator 驱动（tools/e2e/miniprogram-messages.mjs）
```javascript
import { createRequire } from 'node:module';
import fs from 'node:fs/promises';
import path from 'node:path';

const require = createRequire(import.meta.url);
const automator = require('miniprogram-automator');
const { MATCH_BASE_URL: BASE, MATCH_WS: WS, MATCH_ORG_ID: ORG, MATCH_DEMAND_ID: DEMAND } = process.env;
const SHOTS = process.env.MATCH_SHOTS || 'docs/evidence';
const headers = { 'X-Org-Id': ORG, 'X-Operator-Id': 'staff-e2e', 'X-Operator-Role': 'staff' };
const call = async (method, url, body) => {
  const res = await fetch(BASE + url, { method, headers: { ...headers, 'Content-Type': 'application/json' }, body });
  const payload = await res.json();
  if (!res.ok) throw new Error(method + ' ' + url + ' http ' + res.status + ' ' + JSON.stringify(payload));
  return payload;
};
const page = async (miniProgram, url) => {
  const current = await miniProgram.reLaunch(url);
  for (let i = 0; i < 40; i += 1) {
    const data = await current.data();
    if (data.loaded) return data;
    await new Promise((r) => setTimeout(r, 250));
  }
  return current.data();
};

const refreshed = await call('POST', '/api/match/demands/' + DEMAND + '/recommendations/refresh');
console.log('STEP refresh recommended=' + refreshed.recommended + ' excluded=' + JSON.stringify(refreshed.excluded));
const recs = (await call('GET', '/api/match/demands/' + DEMAND + '/recommendations')).items;
if (recs.length < 3) throw new Error('expected at least 3 recommendations');
const miniProgram = await automator.connect({ wsEndpoint: WS });
await miniProgram.callWxMethod('setStorageSync', 'apiBase', BASE);
await fs.mkdir(SHOTS, { recursive: true });
const url = '/pages/messages/index?orgId=' + encodeURIComponent(ORG) + '&demandId=' + encodeURIComponent(DEMAND);

const before = await page(miniProgram, url);
console.log('STEP before_confirm items=' + before.items.length);
if (before.error || before.items.length !== 0) throw new Error('expected empty list before confirm');
await miniProgram.screenshot({ path: path.join(SHOTS, 'ac2-before-confirm.png') });

const approved = await call('POST', '/api/match/recommendations/approve', JSON.stringify({ recommendation_ids: recs.slice(0, 2).map((r) => r.id) }));
console.log('STEP approve approved=' + approved.approved + ' messages_created=' + approved.messages_created);
if (approved.approved !== 2 || approved.messages_created !== 2) throw new Error('approve did not create two messages');

const after = await page(miniProgram, url);
console.log('STEP after_confirm items=' + after.items.length);
if (after.items.length !== 2) throw new Error('expected two messages after confirm');
await miniProgram.screenshot({ path: path.join(SHOTS, 'ac2-after-confirm.png') });
console.log('RESULT: 4/4 automator checks passed');
await miniProgram.disconnect();
process.exit(0);
```

## 七、验收对照表
| AC | 做法 | 验证位置 | 可数判据 | 边界 3 条 | 反向对照 | 证据 |
|---|---|---|---|---|---|---|
| AC1 | 六规则按序排除 | refresh | excluded={publisher_self:1,left_member:1,below_min_score:3}、3 家、[100,92,84] | 缺摘要/软删/异站点；恢复会籍 5 家 | 同左 | 02b/03/07 |
| AC2 | 确认才落库写 notified_at | pytest+automator | 0 条→2 家各 1→页面 2 条 | 重复 409/403/404/回滚；刷新不重推 | 同左 | 03/10 |
| AC3 | 原因写 reject_reason+事件 | reject | 三处同值、rejected | 空白/501 字 422、二次 409；通过后 409 | 同左 | 03/07 |
| AC4 | 采纳=approved∧notified；总数=未软删 | adoption-rate | total=3、adopted=2、0.6667、2/3 | 确认前 0.0；空域 null/0/0；落库失败不计 | 软删后 1.0 | 03/07/11 |

四条断言见 tests/test_ac*.py，逐条打印在 docs/checks/07-ac-states.log。

## 八、交付物清单
app/core/settings.py、services/{matching,push,metrics}.py、api/{match,mini,metrics}.py、0001 迁移、seed_candidates.py、selfcheck_matching.py、scenario.py；用例 6 文件 30 例 + e2e 1 例；miniapp/、tools/e2e；接口 11 条（README 表）。

## 九、Contract
**依赖**：Python 3.11.9、PG16、Node 26.13.1、开发者工具+automator 0.13.0；MATCH_DB_URL 必填，MATCH_DB_SCHEMA/MATCH_MIN_SCORE 与 5 个 MATCH_* 阈值均走环境变量。
**复现**：pip install → 0；alembic upgrade head → 0；seed + pytest → 0（30 passed, 1 deselected）；mypy/ruff/build/report_ac_states → 0（38 文件、17/17）；MATCH_E2E_MINIPROGRAM=1 pytest tests/e2e -m e2e → 0（4/4）；selfcheck_matching.py → 0（RESULT: offline self-check passed）。默认 30 例需 PG16，automator 需开发者工具，日志见 docs/checks 03/10/11。

## 十、边界与坑
- 阈值 import 时读 env，运行中改需重启；非法值抛 ValueError（含变量名）。
- approve 单事务，find_message + uq_mini_messages_live_recommendation 双重防重，重复 409，软删 pending 不进分母。
- 外部通道未接，落库即 status=sent；空域 null/0/0；标题正文纯文本渲染。
- 小程序 e2e 依赖开发者工具，未设 env 时跳过；启动见 README。