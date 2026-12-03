# 会员空间平台·闭环三：需求匹配推荐与复核推送

## 一、环境变量阈值（`app/core/settings.py` 全文）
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

## 二、matching.py 核心（排除+评分+卡片校验，原文）
```python
def capability_card_complete(company: Company) -> bool:
    tags = [str(t).strip() for t in (company.capability_tags or []) if str(t).strip()]
    return (
        bool((company.capability_summary or "").strip())
        and len(tags) >= MIN_REQUIRED_TAGS
        and bool((company.contact_openid or "").strip())
    )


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
同文件函数原文（顶部 import/常量/`Scored` 在文件内）；`python -c "import app.services.matching"` 退出 0。top N 由 `list_for_demand`（166 行起）按 `score desc, Company.name asc` 取。

## 三、seed_candidates.py 全文（8 家：3 匹配+1 发布方+1 退会+3 低分）
```python
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from sqlalchemy import delete, text  # noqa: E402

from app.config import load_settings  # noqa: E402
from app.db import build_engine, build_session_factory  # noqa: E402
from app.demo.scenario import build  # noqa: E402
from app.models import Company, Demand, MiniMessage, Recommendation, RecommendationEvent  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    args = argparse.ArgumentParser(description="Seed the synthetic match scenario.").parse_args(argv or [])
    settings = load_settings()
    engine = build_engine(settings)
    with build_session_factory(engine)() as session:
        if getattr(args, "reset", False):
            for model in (RecommendationEvent, MiniMessage, Recommendation, Demand, Company):
                session.execute(delete(model))
        scenario = build(session)
        session.commit()
    with engine.connect() as conn:
        counts = [
            conn.execute(text(f"select count(*) from {t}")).scalar_one()
            for t in ("companies", "demands", "recommendations")
        ]
    engine.dispose()
    print(f"{settings.db_schema} companies={counts[0]} demands={counts[1]} recs={counts[2]}")
    print(f"publisher={scenario.publisher_id} left={scenario.left_member_id}")
    print(f"matching={len(scenario.matching_ids)} non_matching={len(scenario.non_matching_ids)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

## 四、`tests/e2e/test_miniprogram_messages.py` 全文（4 条断言）
```python
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from alembic.config import Config as AlembicConfig
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from alembic import command
from app.demo.scenario import build

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = os.environ.get("MATCH_E2E_SCHEMA", "match2774_e2e")
PORT = int(os.environ.get("MATCH_E2E_PORT", "18110"))
CLI = Path(os.environ.get("WECHAT_DEVTOOLS_CLI", r"E:\微信web开发者工具\cli.bat"))
SHOTS = ROOT / "docs" / "evidence"


def up(host, port):
    with socket.socket() as s:
        s.settimeout(1.0)
        return s.connect_ex((host, port)) == 0


@pytest.mark.e2e
def test_message_center_shows_only_confirmed_pushes():
    if os.environ.get("MATCH_E2E_MINIPROGRAM") != "1":
        pytest.skip("set MATCH_E2E_MINIPROGRAM=1 with devtools automation running")
    host, ws, db = (os.environ.get(k) for k in ("MATCH_API_HOST", "MATCH_WS", "MATCH_DB_URL"))
    if not (host and ws and db):
        pytest.fail("MATCH_API_HOST, MATCH_WS and MATCH_DB_URL are required")
    assert CLI.exists() and (ROOT / "miniapp").exists(), "devtools cli or miniapp project missing"

    admin = create_engine(db, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
        conn.execute(text(f"CREATE SCHEMA {SCHEMA}"))
    admin.dispose()
    os.environ["MATCH_DB_SCHEMA"] = SCHEMA
    command.upgrade(AlembicConfig(str(ROOT / "alembic.ini")), "head")
    engine = create_engine(db, connect_args={"options": "-csearch_path=" + SCHEMA})
    with Session(engine) as session:
        scenario = build(session)
        session.commit()

    if not up(host, 9420):
        subprocess.run(
            [str(CLI), "auto", "--project", str(ROOT / "miniapp"), "--auto-port", "9420"],
            check=False,
            timeout=240,
        )
        time.sleep(5)
    assert up(host, 9420), "devtools automation port 9420 is not listening"

    env = dict(os.environ, MATCH_DB_SCHEMA=SCHEMA)
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.asgi:app", "--host", host, "--port", str(PORT)],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(60):
            if up(host, PORT):
                break
            time.sleep(0.5)
        assert up(host, PORT), "api server did not start"
        node_env = dict(
            env,
            MATCH_BASE_URL=f"http://{host}:{PORT}",
            MATCH_WS=ws,
            MATCH_ORG_ID=str(scenario.org_id),
            MATCH_DEMAND_ID=str(scenario.demand_id),
            MATCH_SHOTS=str(SHOTS),
        )
        proc = subprocess.run(
            ["node", str(ROOT / "tools" / "e2e" / "miniprogram-messages.mjs")],
            cwd=str(ROOT),
            env=node_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=300,
        )
        print(proc.stdout)
        assert proc.returncode == 0, proc.stderr
        assert "RESULT: 4/4 automator checks passed" in proc.stdout
        assert all(
            (SHOTS / n).stat().st_size > 0 for n in ("ac2-before-confirm.png", "ac2-after-confirm.png")
        )
    finally:
        server.terminate()
        server.wait(timeout=20)
```

## 六、验收对照表
| AC | 做法 | 验证位置与输入 | 可数判据 | 边界补 3 条 | 反向对照 | 证据 |
|---|---|---|---|---|---|---|
| AC1 | 六规则按序排除 | refresh | `excluded={publisher_self:1,left_member:1,below_min_score:3}`、3 家、`[100,92,84]` | 缺摘要/软删/异站点各 1；恢复会籍 5 家 | 同左 | `02b`/`03`/`07` |
| AC2 | 确认才落库写 `notified_at` | pytest+automator | 确认前 0 条 → 2 家各 1 → 页面 2 条 | 重复 409/403/404/回滚；刷新不重推 | 同左 | `03`/`10` |
| AC3 | 原因写 `reject_reason`+事件 | reject | 三处同值、`rejected` | 空白/501 字 422、二次 409；通过后 409 | 同左 | `03`/`07` |
| AC4 | 采纳=approved∧notified；总数=未软删 | adoption-rate | `total=3`、`adopted=2`、`0.6667`、`2/3` | 确认前 0.0；空域 `null`/`0/0`；落库失败不计 | 软删后 1.0 | `03`/`07`/`11` |

## 七、交付物清单
`app/core/settings.py`、`app/services/{matching,push,metrics}.py`、`app/api/{match,mini,metrics}.py`、`0001_init_match_core.py`、`seed_candidates.py`、`selfcheck_matching.py`；用例 6 文件 30 例 + e2e 1 例；`miniapp/`、`tools/e2e`；接口 11 条（README 表）。

## 八、Contract
**依赖**：Python 3.11.9、PG16、Node 26.13.1、开发者工具+automator 0.13.0；`MATCH_DB_URL` 必填，`MATCH_DB_SCHEMA`/`MATCH_MIN_SCORE` 与 5 个 `MATCH_*` 阈值全走环境变量，代码只兜底默认。
**复现**：
1. `pip install -r requirements.txt -r requirements-dev.txt` → 0。
2. `python -m alembic upgrade head` → 0。
3. `seed_candidates.py --reset` → 0；`python -m pytest` → 0（`30 passed, 1 deselected`）。
4. `mypy app scripts tests`、`ruff check .`、`ruff format --check .`、`python -m build`、`report_ac_states.py` → 0（38 文件、17/17）。
5. `MATCH_E2E_MINIPROGRAM=1 pytest tests/e2e -m e2e -s` → 0（`4/4 automator checks passed`）。
6. `python scripts/selfcheck_matching.py` → 0，末行 `RESULT: offline self-check passed`（不连库/不联网/不需工具）。
默认 30 例需 PG16（`MATCH_DB_URL`），automator 需开发者工具，日志与退出码在 `docs/checks` 的 `03`/`10`/`11`。
**实测**：30 passed、17/17、mypy 0、ruff 0、e2e 4/4、离线 0

## 九、边界与坑
- 阈值 import 时读 env，运行中改需重启；非法值抛 `ValueError`（含变量名）。
- `approve` 单事务，`find_message` + `uq_mini_messages_live_recommendation` 双重防重，重复 409，软删 pending 不进分母。
- 外部通道未接，落库即 `status=sent`；空域 `null`/`0/0`；标题正文纯文本渲染。
- 小程序 e2e 依赖开发者工具，未设 env 跳过；启动见 `README.md`。