# 会员空间平台·闭环三：需求匹配推荐生成与员工复核推送（pid 2774）

合成数据端到端：8 家候选企业 → 排除规则 → 推荐列表 → 员工勾选 2 家确认 → 消息中心各 1 条 → 驳回 1 条留原因 → 采纳率 2/3。

## 一、验收对照表

### AC1 发布方与已退会企业不在推荐列表中
- 做法：`POST /api/match/demands/{demand_id}/recommendations/refresh` 扫描同租户未删除企业，按 `publisher_self → soft_deleted → left_member → tenant_mismatch → incomplete_capability_card → below_min_score` 判定，命中即排除并累加 `excluded.<原因>`；得分 = 方向匹配 60 + 标签 8/项（上限 32）+ 能力卡完整 8，低于 `min_score`(60) 不入列表。
- 验证位置与输入：`tests/test_ac1_exclusion.py::test_ac1_refresh_excludes_publisher_and_left_member`；请求 `POST /api/match/demands/{demand_id}/recommendations/refresh`，头 `X-Org-Id` 为本租户 UUID。
- 可数判据：`candidates_scanned=8`、`recommended=3`、`created=3`、`excluded={"publisher_self":1,"left_member":1,"below_min_score":3}`、`scores=[100,92,84]` 且降序、发布方与退会企业 ID 都不在 `items`。
- 边界补 3 条：`test_ac1_boundary_incomplete_capability_card_excluded`（能力卡缺摘要 → `incomplete_capability_card=1`，扫描 9 家仍推荐 3）；`test_ac1_boundary_soft_deleted_candidate_excluded`（`deleted_at` 非空 → `soft_deleted=1`）；`test_ac1_boundary_other_site_candidate_excluded`（异地站点 → `tenant_mismatch=1`）。
- 反向对照：`test_ac1_reverse_control_exclusions_follow_state_not_fixture` 把退会企业 `membership_status` 改回 `active`、把一家新能源企业方向改成智能制造后重刷，`recommended` 3→5、`created=2`，两家 ID 均出现而发布方仍不在；再把 `min_score` 调到 30 重建应用，`recommended=5`、`excluded={"publisher_self":1,"below_min_score":2}`。
- 证据：`docs/checks/03-pytest.log`、`docs/checks/07-ac-states.log`（AC1 四行）

### AC2 确认前消息为空，确认后 2 家企业各 1 条
- 做法：推送只发生在 `POST /api/match/recommendations/approve`（或单条 approve）。`review.approve_many` 校验租户与 `pending_review` 状态，逐条 `push.deliver` 写 `mini_messages`（`channel=mini_message_center`、`biz_type=match_recommendation`、`status=sent`）并回填 `notified_at`；`refresh` 不推送。
- 验证位置与输入：`tests/test_ac2_push.py::test_ac2_no_message_before_confirmation`、`::test_ac2_two_confirmed_companies_each_receive_one_push`；请求 `GET /api/mini/companies/{company_id}/messages`、`GET /api/mini/messages`、`POST /api/match/recommendations/approve`（body `{"recommendation_ids":[第一条,第二条]}`）。
- 可数判据：确认前三家 `total=0`、`items=[]`、全量 `total=0`；确认后 `approved=2`、`messages_created=2`，前两家各 `total=1`、第三家 `total=0`，库内 `mini_messages` 计数 = 2，消息体含需求标题与分数、`recommendation_id` 对得上、详情 `notified_at` 非空。
- 边界补 3 条：`test_ac2_boundary_reconfirm_conflicts_without_duplicate`（重复通过 409 `recommendation_already_reviewed`，消息仍 1 条）；`test_ac2_boundary_batch_confirmation_is_atomic`（批量混入已通过项 → 409，整批回滚，被选企业仍 `pending_review`、0 条消息）；`test_ac2_boundary_role_and_tenant_guard`（`X-Operator-Role: member` → 403 `operator_role_denied`；缺 `X-Operator-Id` → 401 `missing_operator`；跨租户 → 404）。
- 反向对照：`test_ac2_reverse_control_refresh_does_not_repush` 通过 2 家后再 refresh，`created=0`、`retained_approved=2`、`recommended=3`，未通过的 1 家 `total=0`，库内仍 2 条。
- 证据：`docs/checks/03-pytest.log`、`docs/checks/07-ac-states.log`（AC2 四行）

### AC3 驳回原因可在推荐记录中查到
- 做法：`POST /api/match/recommendations/{recommendation_id}/reject` 写 `status=rejected`、`reject_reason`、`reviewed_by`、`reviewed_at`，同时落 `recommendation_events`（`action=reject`、`from_status=pending_review`、`to_status=rejected`、`reason` 同文）；原因长度 1..500，纯空白按无效处理。
- 验证位置与输入：`tests/test_ac3_reject_reason.py::test_ac3_reject_reason_recorded`，body `{"reason":"本期产能已满，先不推送"}`，随后读详情、`?status=rejected` 列表与 `/events`。
- 可数判据：详情 `status=rejected`、`reject_reason==REASON`、`reviewed_by=="staff-901"`、`notified_at is None`；驳回列表 `total=1` 且首条 `reject_reason==REASON`；`events` 中 reject 事件恰 1 条，`reason`、`from_status=pending_review`、`to_status=rejected` 全对。
- 边界补 3 条：空白原因 → 422 且库内仍 `pending_review`、`reject_reason` 为 null、`reviewed_by` 为 null；501 字原因 → 422；缺 `reason` 字段 → 422。
- 反向对照：`test_ac3_boundary_second_reject_conflicts` 二次驳回 409 且保留第一次原因、事件仍 1 条；`test_ac3_reverse_control_approved_cannot_be_rejected` 先通过再驳回 409，状态仍 `approved`、`reject_reason` 为 null。
- 证据：`docs/checks/03-pytest.log`、`docs/checks/07-ac-states.log`（AC3 五行）

### AC4 采纳率接口值等于本用例构造的期望值
- 做法：`GET /api/match/metrics/adoption-rate` 按 `adopted / total` 计算；`adopted` = `status=approved` 且 `notified_at` 非空，`total` = 未删除推荐；`rate` 四舍五入 4 位，同时返回约分分数与公式，`total=0` 返回 `null` 与 `0/0`。
- 验证位置与输入：`tests/test_ac4_adoption_rate.py::test_ac4_rate_equals_constructed_expectation`，先确认前 2 条、驳回第 3 条，再带 `demand_id` 查询。
- 可数判据：`recommendation_total=3`、`recommendation_adopted=2`、`adoption_rate=0.6667`（等于 `round(2/3,4)`）、`adoption_rate_fraction="2/3"`；带与不带 `demand_id` 结果一致。
- 边界补 3 条：`test_ac4_boundary_pending_rows_lower_the_rate`（全待审 → 0.0；只通过 1 条 → 0.3333 与 `1/3`）；`test_ac4_boundary_empty_scope_has_no_rate`（无候选需求 → `recommended=0`、`rate is None`、`0/0`）；`test_ac4_boundary_org_scope_is_isolated`（另一租户 → `total=0`、`rate is None`）。
- 反向对照：`test_ac4_reverse_control_soft_delete_leaves_the_denominator` 软删被驳回项后 → `total=2`、`1.0`、`1/1`；`test_ac4_reverse_control_repeated_refresh_keeps_denominator` 重复 refresh → `created=0`、`total=3`、`adopted=0`，分母不虚增。
- 证据：`docs/checks/03-pytest.log`、`docs/checks/07-ac-states.log`（AC4 四行）

## 二、交付物清单

用例：`tests/test_ac1_exclusion.py`(7)、`tests/test_ac2_push.py`(6)、`tests/test_ac3_reject_reason.py`(6)、`tests/test_ac4_adoption_rate.py`(6)、`tests/test_contract.py`(3)、`tests/test_migrations.py`(2)，共 30 例；夹具 `tests/conftest.py`、`tests/support.py`（`staff_headers`、`refresh`、`approve`、`reject`、`company_messages`、`adoption_rate`）。
候选企业构造：`app/demo/scenario.py`（`build`、`add_candidate`、`det` 稳定 UUID5、`DIRECTION="智能制造"`、`DEMAND_TITLE`、`REQUIRED_TAGS`、`BUDGET_CENTS=4_800_000`）与 `scripts/seed_candidates.py --reset`。
运行报告：`docs/checks/00-env.log`~`08-miniprogram-scope.log` 与 `docs/checks/README.md`；状态表由 `scripts/report_ac_states.py` 生成 17 行断言；`scripts/schema_tables.py` 打印表与索引；说明 `README.md`。
接口：`POST /api/match/demands/{demand_id}/recommendations/refresh`、`GET /api/match/demands/{demand_id}/recommendations`、`POST /api/match/recommendations/approve`、`POST /api/match/recommendations/{recommendation_id}/approve`、`POST /api/match/recommendations/{recommendation_id}/reject`、`GET /api/match/recommendations/{recommendation_id}`、`GET /api/match/recommendations/{recommendation_id}/events`、`GET /api/mini/messages`、`GET /api/mini/companies/{company_id}/messages`、`GET /api/match/metrics/adoption-rate`、`GET /health`。
字段：`RefreshOut{candidates_scanned,recommended,created,updated,removed,retained_approved,min_score,excluded,items}`、`RecommendationOut{id,demand_id,company_id,company_name,score,reason,status,reject_reason,reviewed_by,reviewed_at,notified_at,created_at}`、`ApproveOut{approved,messages_created,items}`、`MiniMessageOut{id,company_id,recommendation_id,demand_id,contact_openid,title,body,biz_type,channel,status,delivered_at,created_at}`、`EventOut{id,recommendation_id,action,actor,from_status,to_status,reason,created_at}`、`AdoptionRateOut{org_id,demand_id,recommendation_total,recommendation_adopted,adoption_rate,adoption_rate_fraction,formula}`。
常量与模型：`DIRECTION_SCORE=60`、`TAG_POINTS=8`、`TAG_SCORE_CAP=32`、`COMPLETENESS_SCORE=8`、`MIN_REQUIRED_TAGS=2`、`CHANNEL="mini_message_center"`、`BIZ_TYPE="match_recommendation"`、`FORMULA`、`AdoptionRatePayload`；表 `Company`、`Demand`、`Recommendation`、`MiniMessage`、`RecommendationEvent`；索引 `uq_recommendations_live_pair`、`uq_mini_messages_live_recommendation`、`ix_recommendations_demand_score`；迁移 `alembic/versions/0001_init_match_core.py`。

## 三、Contract

### 3.1 依赖与运行环境
- Python 3.11.9；PostgreSQL 16.16（pgvector 0.8.7）；Node 26.13.1；git 2.54.0。
- 运行依赖 fastapi==0.115.6、uvicorn==0.34.0、SQLAlchemy==2.0.36、psycopg[binary]>=3.2,<4、alembic==1.14.0、pydantic==2.10.4；开发依赖 pytest==8.4.2、pytest-asyncio==1.5.0、httpx==0.27.2、mypy==1.11.2、ruff==0.17.6、build==1.6.1。
- 环境变量：`MATCH_DB_URL`（必填）、`MATCH_DB_SCHEMA`（默认 `match2774`，正则 `^[a-z][a-z0-9_]{0,62}$`）、`MATCH_MIN_SCORE`（默认 60）；口令只从环境变量读。
- 表结构：5 张业务表统一带 `id`(UUID)/`org_id`/`site_id`/`created_at`/`created_by`/`updated_at`/`deleted_at`；金额以分存储（`budget_cents`）；不引入境外 SDK；合成数据不含真实客户名。

### 3.2 逐条复现步骤（含断言与退出码）
1. `python -m pip install -r requirements.txt -r requirements-dev.txt` → 0（`01-install.log`）。
2. `MATCH_DB_SCHEMA=match2774_cli python -m alembic upgrade head` → 0；`alembic current` 显示 `0001_init_match_core (head)`；`scripts/schema_tables.py` 输出 6 张表且含三个关键索引（`02-alembic-upgrade.log`）。
3. `python -m pytest -v` → 0，`30 passed in 52.57s`（`03-pytest.log`）。
4. `python -m mypy app scripts tests` → 0，`Success: no issues found in 33 source files`（`04-typecheck.log`）。
5. `python -m ruff check .` → 0 与 `python -m ruff format --check .` → 0（`05-lint.log`）。
6. `python -m build` → 0，wheel 19585 字节、sdist 20005 字节（`06-build.log`）。
7. `python scripts/report_ac_states.py` → 0，末行 `RESULT: 17/17 checks passed`（`07-ac-states.log`）。
8. `node tools/automator-version.mjs` → 0（0.13.0）；`node tools/automator-connect-probe.mjs` → 2，报未打开带自动化开关的项目窗口（`08-miniprogram-scope.log`）。

### 3.3 实测数字
- 扫描 8 家：推荐 3 家，分数 100/92/84；排除 `publisher_self=1`、`left_member=1`、`below_min_score=3`。
- 确认 2 条：`messages_created=2`、消息库 2 条、第三家 0 条；重复确认 409 不重复写。
- 驳回 1 条：原因在详情/列表/事件三处可读；上限 500 字，超限 422。
- 采纳率 `total=3`、`adopted=2`、`rate=0.6667`、`fraction=2/3`；软删驳回项后 2/2=1.0；重复 refresh 分母仍 3。
- 规模：6 个测试文件 30 个用例；端到端 17 条断言全 PASS。

## 四、工程边界与专有坑
- 幂等刷新：`recommendations` 部分唯一索引 `(demand_id, company_id) WHERE deleted_at IS NULL`；`pending_review` 更新分数、`approved/rejected` 保留并计入 `retained_approved`、落选 `pending_review` 软删并计入 `removed`，故重复刷新不重推、不虚增分母。
- 推送去重：`mini_messages` 按 `recommendation_id` 建部分唯一索引，`push.find_message` 先查后写，重复确认在服务层先返回 409。
- 踩过的坑：`mini_messages.channel` 初版 `varchar(16)` 装不下 `mini_message_center`，报 `StringDataRightTruncation`，已统一改 `varchar(32)` 并同步迁移。
- 迁移比对要用单独连接：默认 `search_path` 含 `public`，同库其他 schema 的表会被 `compare_metadata` 判为多余对象（曾报 39 条差异）；`tests/test_migrations.py` 用只含被测 schema 的 engine，结束 `dispose`。
- 租户隔离：`X-Org-Id` 由网关注入，跨租户访问一律 404 而非 403，避免泄露资源是否存在；服务不做签名验签。
- 小程序侧只交付消息中心存储与读接口，本单无小程序前端；`miniprogram-automator` 已装未连上自动化窗口，AC2 以消息中心接口与库内计数取证，接前端时用同一读接口断言“确认前 0 条、确认后各 1 条”。
- 外部通道未接入，落库即 `status=sent`；生产接入替换 `app/services/push.py::deliver`，状态机不变。
- 时间一律 UTC；`adoption_rate` 同时给 4 位小数与约分分数，空域返回 `null` 与 `0/0`，前端需显式处理。
