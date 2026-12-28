【单号 18719 · labkit 试剂与危化品领用管控题包】delivering / 2026-12-28

一道完整的「FastAPI + React·功能开发」全栈任务：高校实验室试剂领用应用已能保存草稿与查看库存，但危化品缺少独立复核、批次扣减没有按先到期先出执行、并发发放会超卖、每日限量与效期规则未在后端强制生效。题目要求在两轮迭代中修正后端业务流程与 React 交互，并保留已有列表与筛选功能。

## 目录

```
TASK.md                题面：领域规则、HTTP 契约、前端行为与判分口径
trajectory.md          两轮需求轨迹（基础领用/FEFO → 双人复核/限量特批/效期）
api/                   初始 workspace：FastAPI 0.115 + SQLAlchemy 2 + Alembic + psycopg 3
web/                   初始 workspace：React 18 + Vite 5 + TypeScript 5 + Vitest 2
verifier/              独立判分器：8 个测试文件、26 个 pytest 用例（黑盒 HTTP + PostgreSQL）
solution/              参考解补丁（行锁、FEFO、双人复核、限量特批、效期预警、前端联动）
alt/                   第二正确实现（条件 UPDATE 原子扣减路线）
evidence/              基线/参考解/第二实现/三类规避的原始运行输出
EVIDENCE.md            AC 逐条证据与运行说明
SOURCES.md             依赖版本、许可证与数据来源授权说明
MANIFEST.sha256        全部交付文件的哈希清单
```

## 快速复现

前置（本机实跑版本）：Python 3.12.14、Node 24.22.3、PostgreSQL 17.6 可连接，且已 `pip install -r api/requirements.txt`、`cd web && npm ci`（已在干净临时目录实测 `added 185 packages`，退出码 0；也可用 `pnpm install --frozen-lockfile`）。本地开发库连接串为 `postgresql://postgres:clawhunt123@127.0.0.1:5433/postgres`，仅用于本机测试，不含任何生产凭证。

```bash
LABKIT_ADMIN_DSN=postgresql://postgres:clawhunt123@127.0.0.1:5433/postgres bash verifier/run.sh baseline
```

同一命令分别传 `baseline`（初始工程实测 5 passed / 21 failed）、`solution`（打参考补丁后 26/26 通过）、`alt`（第二实现 26/26 通过）、`evade-1`、`evade-2`、`evade-3`（实测分别在权限、并发、自复核目标上失败）。脚本复制到临时目录执行，不修改当前工作树。

前端另有 6 例 Vitest：`cd web && npm test`，参考解与第二实现均 6/6 通过；初始工程实测 2 passed / 4 failed。端到端脚本 `npm run e2e` 需要先启动已灌种的 API 与前端，输出见 `evidence/ui/manifest.json`。

环境版本与偏差、逐条 AC 映射见 [EVIDENCE.md](EVIDENCE.md)。
