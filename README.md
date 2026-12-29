【单号 18719 · labkit 试剂与危化品领用管控题包】delivered / 2026-12-29（第 2 版，修复独立审查第 1 轮缺陷；第 2 轮独立审查 Agent 复审 PASS，AC3 人类独立工程师复核待完成）

一道完整的「FastAPI + React·功能开发」全栈任务：高校实验室试剂领用应用已能保存草稿与查看库存，但危化品缺少独立复核、批次扣减没有按先到期先出执行、并发发放会超卖、每日限量与效期规则未在后端强制生效。题目要求在两轮迭代中修正后端业务流程与 React 交互，并保留已有列表与筛选功能。

## 目录

```
TASK.md                题面：领域规则、HTTP 契约、前端行为与判分口径
trajectory.md          两轮需求轨迹（基础领用/FEFO → 双人复核/限量特批/效期）
api/                   初始 workspace：FastAPI 0.115 + SQLAlchemy 2 + Alembic + psycopg 3（seed 历史流水可重放）
web/                   初始 workspace：React 18 + Vite 5 + TypeScript 5 + Vitest 2 + Edge E2E 证据脚本
verifier/              独立判分器：9 文件 45 个 pytest + canonical 前端 10 例 + canonical E2E 17 画面
verifier/web/canonical 不可被候选人改写的测试、Vite 配置与 package-lock 副本
solution/              参考解补丁（行锁 + 锁后取 created_at、FEFO、双人复核、限量特批、效期、前端）
alt/                   第二正确实现（条件 UPDATE + RETURNING + 锁后时间戳）
evidence/              基线/参考解/alt/6 个负例的完整 verifier 日志、并发循环、seed 重放与 17 张截图
EVIDENCE.md             AC 逐条证据、缺陷处置记录与运行说明
REVIEW_LOG.md           第 2 轮独立复审记录（独立审查 Agent，AI）与 AC3 人类工程师复核待办
SOURCES.md             依赖版本、许可证与数据来源授权说明
MANIFEST.sha256        全部交付文件的哈希清单
```

## 快速复现

前置（本机实跑版本）：Python 3.12.14、Node 24.22.3、PostgreSQL 17.6 可连接，且已 `pip install -r api/requirements.txt`、`cd web && npm ci`（干净目录实测 `added 185 packages`，退出码 0；也可 `pnpm install --frozen-lockfile`）。`LABKIT_ADMIN_DSN` 默认本机测试库 `postgresql://postgres:clawhunt123@127.0.0.1:5433/postgres`，仅开发测试，不含生产凭证。

```bash
LABKIT_ADMIN_DSN=postgresql://postgres:clawhunt123@127.0.0.1:5433/postgres bash verifier/run.sh solution
```

`verifier/run.sh` 从当前 `HEAD` 临时导出、应用对应补丁，再依次运行后端 pytest 45 例、canonical Vitest 10 例与 canonical Edge E2E（41 条断言、17 张截图）；全部在临时目录/临时数据库/临时端口中执行，不修改工作树。`web/node_modules` 缺失时按提示先在 `web/` 执行 `npm ci`。

已实测模式（完整日志在 `evidence/*_verifier.txt`）：

| 模式 | 后端 pytest | canonical Vitest | E2E |
|---|---|---|---|
| baseline | 33 failed / 12 passed | 6 failed / 4 passed | 首个待复核中文标签断言失败 |
| solution | 45 passed | 10 passed | 41 断言 / 17 图通过 |
| alt | 45 passed | 10 passed | 41 断言 / 17 图通过 |
| evade-1（只在 React 隐藏按钮） | 4 failed / 41 passed | 10 passed | 通过 |
| evade-2（无锁读改写） | 2 failed / 43 passed | 10 passed | 通过 |
| evade-3（只存复核人不验本人） | 1 failed / 44 passed | 10 passed | 通过 |
| incomplete（删归属/特批上限/发放上限） | 5 failed / 40 passed | 10 passed | 通过 |
| web-label（状态文案互换） | 45 passed | 1 failed / 9 passed | 标签断言失败 |
| web-self-review（本人仍可点复核） | 45 passed | 1 failed / 9 passed | 本人复核提示断言失败 |

可单独运行前端与 E2E：`bash verifier/run-web.sh solution`；也可在已启动 API（8207）与 Vite（5273）后 `cd web && npm run e2e`。harness 会覆盖恢复 canonical 测试、配置与 package-lock，不信任工作区内的测试文件。

独立验证环境版本与偏差、逐条 AC 映射、D1–D7 处置见 [EVIDENCE.md](EVIDENCE.md)。
