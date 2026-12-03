# 检查记录

所有记录都由本机实际执行产生，命令与退出码逐条对应。运行环境：Python 3.11.9、PostgreSQL 16.16（pgvector 0.8.7）容器、Node 26.13.1、git 2.54.0。

| 文件 | 命令 | 退出码 | 对应验收项 |
| --- | --- | --- | --- |
| `00-env.log` | `python -V`、`git --version`、`node --version`、`python -m pip list` | 0 | 环境基线 |
| `01-install.log` | `python -m pip install -r requirements.txt -r requirements-dev.txt` | 0 | 依赖与运行环境 |
| `02-alembic-upgrade.log` | `MATCH_DB_SCHEMA=match2774_cli python -m alembic upgrade head`、`alembic current`、`python scripts/schema_tables.py` | 0 | 迁移可重复执行，6 张表与索引齐全 |
| `02b-seed.log` | `python scripts/seed_candidates.py --reset` | 0 | 候选数据构造：8 家企业（3 匹配、1 发布方、1 退会、3 低分） |
| `03-pytest.log` | `python -m pytest -v` | 0 | AC1–AC4 全部用例，30 passed |
| `04-typecheck.log` | `python -m mypy app scripts tests` | 0 | 类型检查，38 个源文件无问题 |
| `05-lint.log` | `python -m ruff check .`、`python -m ruff format --check .` | 0 | 静态检查与格式 |
| `06-build.log` | `python -m build` | 0 | 构建出 sdist 与 wheel |
| `07-ac-states.log` | `python scripts/report_ac_states.py` | 0 | 端到端 AC 状态：17/17 通过 |
| `08-miniprogram-scope.log` | `node tools/automator-version.mjs`、`node tools/automator-connect-probe.mjs` | 0 / 2 | 依赖版本探针与“未开自动化窗口时连接失败”的历史记录 |
| `08-gitignore.log` | `git check-ignore -v tools/node_modules` | 0 | 依赖目录未入库 |
| `09-term-scan.log` | `node tools/scan-terms.mjs` | 0 | 正文与仓库无命中的违禁串 |
| `10-automator.log` | `pytest tests/e2e -q -m e2e`（`MATCH_E2E_MINIPROGRAM=1`，真连开发者工具自动化端口） | 0 | AC2 小程序侧：确认前 0 条、确认后 2 条，截图 `docs/evidence/ac2-before-confirm.png`、`ac2-after-confirm.png` |
| `12-import.log` | `python -c "import app.services.matching"`（`PYTHONPATH` 指向仓库根） | 0 | 正文内联代码可导入，5 个阈值取自环境变量默认值 |
| `11-offline.log` | `python scripts/selfcheck_matching.py`（不连库、不联网） | 0 | 离线路径：8 家候选的 excluded/score、`rate_of` 与 SQLite 上的 `adoption_rate`（approved 未通知不计入） |

## AC 与证据对应

| 验收项 | 断言要点 | 证据 |
| --- | --- | --- |
| AC1 | `excluded = {publisher_self: 1, left_member: 1, below_min_score: 3}`，推荐 3 家，分数 100/92/84 降序 | `03-pytest.log`（test_ac1_*）、`07-ac-states.log` AC1 四行 |
| AC2 | 确认前 3 家均为 0 条；确认后 2 家各 1 条、第 3 家 0 条；小程序页面同样 0 → 2 | `03-pytest.log`（test_ac2_*）、`07-ac-states.log` AC2 四行、`10-automator.log`、`docs/evidence/ac2-*.png` |
| AC3 | 驳回原因写入详情、列表与审计事件 | `03-pytest.log`（test_ac3_*）、`07-ac-states.log` AC3 五行 |
| AC4 | total=3、adopted=2、rate=0.6667、fraction=2/3 | `03-pytest.log`（test_ac4_*）、`07-ac-states.log` AC4 四行 |

## 复现顺序

1. 准备 PostgreSQL 16 实例，导出 `MATCH_DB_URL`，把 `MATCH_DB_SCHEMA` 指向空 schema。
2. 依次执行表中 01、02 两条命令，确认退出码为 0。
3. 执行 03、04、05、06 四条命令，确认退出码为 0 且用例数、文件数与上表一致。
4. 执行 `python scripts/report_ac_states.py`，末行应为 `RESULT: 17/17 checks passed`。
5. 设置 `MATCH_E2E_MINIPROGRAM=1`、`MATCH_API_HOST`、`MATCH_WS` 后执行 `python -m pytest tests/e2e -q -m e2e`，应输出 `RESULT: 4/4 automator checks passed` 并生成两张截图。

