# clawhunt-2774-match-recommend

会员空间平台闭环三：需求匹配推荐生成 + 员工复核 + 小程序消息推送 + 采纳率统计。全部数据为合成数据，不含真实客户信息。

## 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/match/demands/{demand_id}/recommendations/refresh` | 生成或刷新推荐，幂等，返回 `excluded` 排除明细 |
| GET | `/api/match/demands/{demand_id}/recommendations` | 工作台列表，按分数降序、同分按企业名升序 |
| POST | `/api/match/recommendations/approve` | 批量确认并推送，整批单事务 |
| POST | `/api/match/recommendations/{recommendation_id}/approve` | 单条确认并推送 |
| POST | `/api/match/recommendations/{recommendation_id}/reject` | 驳回，`reason` 长度 1..500 |
| GET | `/api/match/recommendations/{recommendation_id}` | 推荐详情（含 `reject_reason`） |
| GET | `/api/match/recommendations/{recommendation_id}/events` | 审计事件（refresh/approve/reject/push） |
| GET | `/api/mini/messages` | 小程序消息中心读接口，支持 `company_id`/`contact_openid`/`demand_id` 过滤 |
| GET | `/api/mini/companies/{company_id}/messages` | 单个会员企业的消息列表 |
| GET | `/api/match/metrics/adoption-rate` | 采纳率，支持 `demand_id` 过滤 |
| GET | `/health` | 探活，返回当前 schema |

鉴权头：`X-Org-Id` 必填；确认/驳回额外要求 `X-Operator-Id` 且 `X-Operator-Role: staff`。

## 环境变量

| 变量 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- |
| `MATCH_DB_URL` | 是 | 无 | PostgreSQL 16 连接串，`postgresql+psycopg://...` |
| `MATCH_DB_SCHEMA` | 否 | `match2774` | 服务使用的 schema，格式 `^[a-z][a-z0-9_]{0,62}$` |
| `MATCH_MIN_SCORE` | 否 | `60` | 进入推荐列表的最低匹配分 |

## 运行

```powershell
python -m pip install -r requirements.txt -r requirements-dev.txt
$env:MATCH_DB_URL = "postgresql+psycopg://<user>:<password>@<host>:<port>/<db>"
$env:MATCH_DB_SCHEMA = "match2774_dev"
python -m alembic upgrade head
python -m uvicorn app.asgi:app --port 8080
```

## 合成数据

```powershell
$env:MATCH_DB_URL = "..."
$env:MATCH_DB_SCHEMA = "match2774_dev"
python scripts\seed_candidates.py --reset
```

脚本写入 1 条已上架需求（方向：智能制造）与 8 家会员企业：3 家方向匹配（期望分 100/92/84）、1 家发布方、1 家已退会、3 家方向不匹配。企业 ID 由固定 UUID5 命名空间派生，重复执行得到同一批 ID。

## 测试与检查

```powershell
python -m pytest -q          # 30 个用例，需要 MATCH_DB_URL 指向可建 schema 的库
python -m mypy app scripts tests
python -m ruff check .
python -m build
python scripts\report_ac_states.py   # 17 条 AC 状态断言
python scripts\schema_tables.py      # 打印当前 schema 的表与索引
```

### 小程序端到端（miniprogram-automator）

```powershell
$env:MATCH_E2E_MINIPROGRAM = "1"
$env:MATCH_E2E_SCHEMA = "match2774_e2e"
$env:MATCH_API_HOST = "<devtools 与 API 监听主机>"
$env:MATCH_WS = "ws://<devtools 自动化主机>:9420"
python -m pytest tests\e2e -q -m e2e
```

用例会重建 e2e schema、跑迁移、灌合成数据、按需调用 `cli.bat auto --auto-port 9420` 打开 `miniapp/`、起临时 uvicorn、用 automator 断言“确认前 0 条 / 确认后 2 条”，并把截图写入 `docs/evidence/`。未设置 `MATCH_E2E_MINIPROGRAM=1` 时该用例跳过，默认测试集仍为 30 个用例。

## 离线自检（无数据库、无网络）

```powershell
python scripts\selfcheck_matching.py
```

脚本在内存里构造 8 家企业，直接调用 `matching` 的纯函数打印 `excluded` 与分数，再用 SQLite 内存库验证 `adoption_rate`：approved 但未通知的推荐不计入 adopted。输出与退出码见 `docs/checks/11-offline.log`。

## 证据

`docs/checks/` 下是逐条命令的真实输出与退出码，`docs/evidence/` 是小程序消息中心的确认前后截图，`docs/checks/README.md` 给出命令、退出码与验收项对应关系。

## 已知限制

- 小程序侧是仓库内最小工程 `miniapp/`（消息中心单页，API 基址由 `storage` 注入），端到端由 `miniprogram-automator` 真跑，日志 `docs/checks/10-automator.log`、截图 `docs/evidence/ac2-*.png`；未覆盖小程序发布与真机。
- 钉钉/短信等外部通道未接入，消息落库即视为已推送（`status=sent`），生产接入真实通道时需替换 `app/services/push.py` 的 `deliver`。
- 采纳率按“已通过且已推送”计数，`total=0` 时返回 `null` 与 `0/0`，调用方需自行处理空域。
- 身份头由网关注入，本服务只做格式与角色校验，不做签名验签。

