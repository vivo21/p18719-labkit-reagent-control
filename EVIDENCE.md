# 验收证据与第 2 版自查说明

本文件记录第 1 轮独立审查 D1–D7 修复后的实际运行结果与第 2 轮独立复审结论。完整原始输出在 [`evidence/`](evidence)；复现命令均从仓库根目录开始。第 2 轮独立复审于 2026-12-29T00:34:43+08:00 完成，受审 commit 为 `649b7845a95d2b0524ce6e1e2378d408e1bf7953`，结论 pass；复审记录与证据索引见 [`REVIEW_LOG.md`](REVIEW_LOG.md) 与本文件 §3.4。交付 commit、远程分支与交付 SHA 见工作台 `selfcheck.md` / `delivery.json`；文中出现的 `649b7845…` 是第 2 轮受审与平台交付的代码 commit，本仓库不在被提交的文件里写该文件所在 commit 自身的 SHA。

## 1. 实测环境

- Windows 11；Python 3.12.14；Node 24.22.3；PostgreSQL 17.6（127.0.0.1:5433）。
- 后端：FastAPI 0.115.14、Uvicorn 0.34.3、SQLAlchemy 2.0.41、Alembic 1.16.2、psycopg 3.2.9、Pydantic 2.11.7、pytest 8.4.1、httpx 0.28.1。
- 前端：React 18.3.1、Vite 5.4.14、TypeScript 5.7.2、Vitest 2.1.9、Testing Library、playwright-core 1.51.1，Edge headless。
- 完整版本/许可证读数见 [`evidence/versions.txt`](evidence/versions.txt)。投标概数写 Python 3.13 / Node 22.23.4；本机实测 Python 3.12.14 / Node 24.22.3，未声称在其他版本实跑。

## 2. 第 1 轮缺陷逐项处置（D1–D7）

### D1（high）并发流水 created_at 与 balance_after 重放顺序

**处置**：

- 参考解在 `SELECT ... FOR UPDATE` 持有用户与批次行锁之后，用数据库 `clock_timestamp()` 取得 `ledger_time` 再写 `StockLedger`；第二实现在每次条件 `UPDATE ... RETURNING` 成功后、行锁仍持有期间取 `clock_timestamp()`。
- 新增 `support.py::assert_ledger_replay`：对全部批次按 `created_at,id` 从 `initial_quantity` 重放每行 `delta`，逐步断言等于 `balance_after`，并断言最终等于 `quantity`；C4 20 并发、C6 顺序、C8 同单并发、C9 并发每日限量均调用或覆盖重放。
- 参考解与第二实现分别连续运行 10 次并发抢 10 瓶用例，全部通过，日志 [`evidence/d1_solution_concurrency_loops.txt`](evidence/d1_solution_concurrency_loops.txt)、[`evidence/d1_alt_concurrency_loops.txt`](evidence/d1_alt_concurrency_loops.txt)。

**证据**：完整 verifier 参考解 `45 passed in 63.55s`、第二实现 `45 passed in 51.70s`；日志 [`evidence/solution_verifier.txt`](evidence/solution_verifier.txt)、[`evidence/alt_verifier.txt`](evidence/alt_verifier.txt)。第 2 版 patch 文件已替换旧版，`solution/fix.patch`、`alt/fix.patch` 与 `api.patch` 同步更新。

### D2（high）verifier 漏测 TASK 明确规则

**处置**：后端 verifier 从 8 文件 26 例扩充为 9 文件 45 例，仍在真实 PostgreSQL + 独立 uvicorn 上黑盒运行；新增用例覆盖审查列出的全部缺口：

- C1：A7 非本人 PATCH/提交 403、非草稿 PATCH 409；A8 空 items/缺失字段 422；A9 空驳回意见仍落非空原因并可重提。
- C2：B6 `partially_issued` 且有复核记录时不可换复核人（同时明确 TASK 措辞并同步 solution/alt）。
- C3：C5 发放指定数量超剩余、试剂不在申请、0/负数、重复明细 422 且无副作用；C6 已发完再发 409、非本人签收 403、重复签收 409；C7 显式多明细不足整单回滚、重复明细 422、有效部分发放；C8 同单 10 并发只成功一次；C9 同申请人两个请求并发共享每日限量。
- C4：D3 特批本人/无资质/库管 403、超申请数量 422、试剂不在申请 422、重复特批 409、草稿状态 409；D4 部分发放后累计特批上限；D5 同日跨申请人/跨试剂隔离且恰好等于限量可用；D6 UTC 跨日（前一日流水移出当日）重置。
- C5/C6：D6 `horizon_days=0/91` 422 与同效期按 id 排序；E5 inventory 可用/过期拆分与批次排序；E6 page/page_size 边界、同时间戳按 id 倒序；E7 缺失/未知用户 401、业务端点无头 401、users/health 公开 200。
- D2 反向负例固化为 `incomplete`：参考解删去 PATCH/提交/签收归属校验、特批数量上限、累计特批上限、发放不超剩余量校验；实际结果 `5 failed, 40 passed`，失败正是 A7、C5、C6、D3、D4，日志 [`evidence/incomplete_verifier.txt`](evidence/incomplete_verifier.txt)。前端 10 例、E2E 在 incomplete 模式下仍通过。

### D3（high）seed 历史流水顺序

**处置**：`api/seed.py` 先按生成时间生成 250 条历史申请计划，按 `created_at + 1h`（即 ledger 时间）与生成序号排序后再顺序扣减批次与写流水，保证插入/扣减顺序与 `(created_at,id)` 一致。新增 `test_f_seed_replay.py::test_f1_seed_history_replays_and_preserves_quantities`：独立建库、执行 Alembic 与 `seed.py --reset`，断言计数 6/20/52/120/253/500、角色 13/4/3、40 普通+12 危化、500 行按 `created_at,id` 重放 0 mismatch、最终 `initial+sum(delta)=quantity` 0 mismatch。

**原始输出**：`seeded after reset: {'labs': 6, 'users': 20, 'reagents': 52, 'batches': 120, 'requests': 253, 'ledger': 500}`；SQL 输出 `0|0`（mismatched_rows|mismatched_batches）。见 [`evidence/seed_replay.txt`](evidence/seed_replay.txt) 与上述 verifier 日志。

### D4（medium）前端与 E2E 不在独立 verifier

**处置**：

- 新增 `verifier/web/canonical/`，保存 canonical `App.spec.tsx`、`setup.ts`、`vite.config.ts`、`tsconfig.json`、`package.json`、`package-lock.json`、`e2e/smoke.mjs`。
- 新增 `verifier/run-web.sh`：从 `git archive HEAD` 临时导出、应用对应 patch，**删除并恢复** `web/src/test` 与 `web/e2e`，覆盖 canonical 配置/package-lock，再执行 `vitest run` 与 Edge E2E。候选工作区的测试、Vite 配置、package 脚本不能影响判分。
- `verifier/run.sh` 在同一命令中先跑后端 45 例，再调用 `run-web.sh`；也支持独立运行 `bash verifier/run-web.sh <mode>`。E2E harness 自动创建临时数据库、迁移/灌种、启动 uvicorn/Vite 临时端口，退出清理。
- 前端 canonical 用例从 6 例扩充到 10 例：新增 label/value 分离与拉丁字符防回归、库存不足/申请锁定错误文案、非资质复核提示。
- 前端规避：`web-label`（状态 pending_review/approved 文案互换）后端 45 passed，但 Vitest `1 failed | 9 passed (10)`、E2E 在“待复核单显示待复核”失败；`web-self-review`（本人仍显示通过/驳回）后端 45 passed，但 Vitest `1 failed | 9 passed (10)`、E2E 在“本人复核卡片显示禁止提示”失败。日志 [`evidence/web-label_verifier.txt`](evidence/web-label_verifier.txt)、[`evidence/web-self-review_verifier.txt`](evidence/web-self-review_verifier.txt)。原 evade-1（前端隐藏、后端不校验）仍被后端 4 条用例拦住。

### D5（medium）截图覆盖不足

**处置**：`web/e2e/smoke.mjs` 与 canonical 副本重写为 41 条状态/DOM 断言、17 张截图；最终参考解 E2E 输出 `{"result":"passed","assertions":41,"screenshots":17}`，见 [`evidence/solution_verifier.txt`](evidence/solution_verifier.txt)、[`evidence/e2e.txt`](evidence/e2e.txt) 和 [`evidence/ui/manifest.json`](evidence/ui/manifest.json)。

17 个画面及用途：

| 文件 | 覆盖状态 |
|---|---|
| 01-request-list-main.png | 主视图、主视图默认列表/表单 |
| 02-review-pending.png | 审批人待复核主状态 |
| 03-review-self-blocked.png | 本人复核禁止提示（无按钮） |
| 04-review-nonqualified.png | 非资质用户仅可读提示（无按钮） |
| 05-review-empty-after-actions.png | 通过/驳回后复核队列结束态 |
| 06-draft-rejected.png | 驳回回草稿、驳回原因与重新提交 |
| 07-approved-awaiting-issue.png | approved 中间态 |
| 08-issued-awaiting-receipt.png | issued 中间态与签收按钮 |
| 09-request-received-locked.png | received 终态、操作按钮消失 |
| 10-request-partially-issued.png | partially_issued 状态与剩余数量 |
| 11-error-daily-limit.png | daily_limit_exceeded → 超过每日限量，需特批 |
| 12-error-insufficient-stock.png | insufficient_stock → 可用库存不足 |
| 13-error-request-locked.png | 陈旧发放按钮 → request_locked → 申请已锁定 |
| 14-filter-received.png | 状态筛选切换为已签收 |
| 15-page-2.png | 下一页切换与第 2 页 |
| 16-inventory.png | 库存看板可用/过期与批次明细 |
| 17-expiry-alerts.png | 效期预警紧急/关注 |

每张截图前滚回顶部、用真实 Edge 全页截图；manifest 记录 caption、实际宽高、SHA-256、渲染文本读数文件与文本 SHA-256。17 张截图 SHA-256 互不相同（脚本断言失败即 exit 1），且人工逐张查看画面与 caption 一致；原 4 张旧图已删除，避免多余/过期证据。

### D6（low）selfcheck 边界覆盖声明超出测试

**处置**：按 D2 补齐实际测试后再声明：空 items 在 A8；非草稿 PATCH 在 A7；特批累计在 D4；UTC 日隔离/跨日在 D5/D6；C6 页边界在 E6；登录与公开端点在 E7。`selfcheck.md` 的本轮边界清单只引用这些实际用例，不再把旧 26 例无法证明的内容写成已覆盖。

### D7（low）渲染文本拉丁扫描与防回归

**处置**：

- E2E 每次截图把 `document.body.innerText` 写到 `evidence/ui/readings/<name>.txt`，剥离合成的 `R-xxx/H-xxx/LOT-...` 数据编码后扫描 `[A-Za-z]{4,}`，要求为空；结果写入 manifest 每条截图的 `latin_words`（17 条全为 `[]`）与 `rendered_text_sha256`，任一非空/读取失败即 exit 1。
- Vitest 新增用例“中文标签不含拉丁字母且接口编码保持小写”：断言 6 个状态/3 个角色/错误码键保持小写 snake_case，所有中文 label 不含 `[A-Za-z]`；canonical 与工作区测试同步。

## 3. 最终实际运行结果

### 3.1 后端 verifier（独立临时库 + 独立 uvicorn）

命令：

```powershell
$env:LABKIT_ADMIN_DSN='postgresql://postgres:clawhunt123@127.0.0.1:5433/postgres'
$env:LABKIT_PYTHON='D:/ClawHunt/deliverables/p18719-labkit-reagent-control/.venv/Scripts/python.exe'
$env:LABKIT_NODE='C:/Users/Hzj/.dsh/dsh-runtimes/dsh-primary-runtime/dependencies/node/bin/node.exe'
& 'C:\Program Files\Git\bin\bash.exe' 'verifier/run.sh' solution
```

9 个测试文件 45 例的映射：

| 文件 | 例数 | 覆盖 |
|---|---:|---|
| `test_a_issuance_flow.py` | 9 | 草稿回读、普通/危化品提交、驳回重提、签收锁定、归属/草稿限制、空明细、空白驳回意见 |
| `test_b_review_workflow.py` | 6 | 独立审批、自复核、角色/资质、不可换复核人、待复核不可发、部分发放后记录保留 |
| `test_c_fefo.py` | 4 | 最早到期优先、跨批次跳过过期、不足整单回滚、同效期按 id |
| `test_c_concurrency_ledger.py` | 8 | 20 并发不超卖并重放、部分发放、顺序重放、显式发放边界、再发/签收归属、多明细原子、同单并发、并发每日限量 |
| `test_d_limits.py` | 6 | 超限拒绝、特批放行、特批角色/范围/数量/重复、累计特批上限、跨申请人/试剂隔离、UTC 跨日 |
| `test_d_expiry_alerts.py` | 4 | 30 天范围、7 天升级、过期冻结、horizon 边界与同效期顺序 |
| `test_e_permissions.py` | 2 | 普通成员不可复核、仅库管可发 |
| `test_e_regression.py` | 5 | 列表筛选/分页、409/422/404、库存拆分、页边界/同时间 id 倒序、认证/公开端点 |
| `test_f_seed_replay.py` | 1 | 独立建库加载 seed，120 批/500 行全量重放与数量守恒 |

最终结果：

```text
baseline:   33 failed, 12 passed   (backend=1)
solution:   45 passed              (backend=0)
alt:        45 passed              (backend=0)
evade-1:    4 failed, 41 passed    (backend=1)
evade-2:    2 failed, 43 passed    (backend=1)
evade-3:    1 failed, 44 passed    (backend=1)
incomplete: 5 failed, 40 passed    (backend=1)
web-label:  45 passed              (backend=0; 前端判分失败)
web-self-review: 45 passed         (backend=0; 前端判分失败)
```

日志逐模式见 `evidence/baseline_verifier.txt`、`solution_verifier.txt`、`alt_verifier.txt`、`evade-1_verifier.txt`、`evade-2_verifier.txt`、`evade-3_verifier.txt`、`incomplete_verifier.txt`、`web-label_verifier.txt`、`web-self-review_verifier.txt`。

### 3.2 canonical 前端与 E2E

- `verifier/run-web.sh` 失败前不会信任工作区测试；`run.sh` 内嵌运行。参考解与 alt 均 `Tests 10 passed (10)`，E2E `41` 断言、`17` 截图。日志 `solution_verifier.txt` 与 `alt_verifier.txt`。
- 基线：Vitest `6 failed | 4 passed (10)`，E2E 在 `待复核单显示待复核` 失败，`web summary: vitest=1 e2e=1`。
- `web-label`：Vitest `1 failed | 9 passed (10)`，E2E 在 `待复核单显示待复核` 失败；`web-self-review`：Vitest `1 failed | 9 passed (10)`，E2E 在 `本人复核卡片显示禁止提示` 失败。
- `evidence/solution_build.txt`：`tsc --noEmit && vite build` 成功，`38 modules transformed`、`built in 1.17s`。

### 3.3 Seed、并发循环与版本

```text
seed: {'labs': 6, 'users': 20, 'reagents': 52, 'batches': 120, 'requests': 253, 'ledger': 500}
replay mismatch rows|batches: 0|0
```

`d1_solution_concurrency_loops.txt` 与 `d1_alt_concurrency_loops.txt` 各 10 次 `1 passed`（`test_c4_twenty_concurrent_issues_do_not_oversell`），验证锁后时间戳不再产生 5 次内偶发重放错序。版本和许可证见 `evidence/versions.txt`。

### 3.4 第 2 轮独立复审记录（2026-12-29）

- 受审版本：`649b7845a95d2b0524ce6e1e2378d408e1bf7953`（`main` 与 `review-p18719` 同一 commit；也是平台提交交付的代码 commit）。
- 复核日期：2026-12-29T00:34:43+08:00。
- 复核执行者：工作台独立审查 Agent（AI，与实现方/执行方不同会话、不同上下文，非实现方；人员/模型标识脱敏）。
- 结论：pass，0 项缺陷。
- 受审交付文件 SHA-256：`af305381caeb1ca2033006ac06ab25ebd65f7c6659c4b139be4e837d94683318`（工作台 `delivery.json`）。
- 证据位置：工作台交付记录 `review.json`、`review.md`（第 2 轮；第 1 轮 fail 记录保留在 `history/` 与 `review-tmp/`）；本仓库 [`REVIEW_LOG.md`](REVIEW_LOG.md)、[`evidence/solution_verifier.txt`](evidence/solution_verifier.txt)、[`evidence/alt_verifier.txt`](evidence/alt_verifier.txt)、[`evidence/d1_solution_concurrency_loops.txt`](evidence/d1_solution_concurrency_loops.txt)、[`evidence/d1_alt_concurrency_loops.txt`](evidence/d1_alt_concurrency_loops.txt)、[`evidence/seed_replay.txt`](evidence/seed_replay.txt)、[`evidence/ui/manifest.json`](evidence/ui/manifest.json)。
- 复核结论摘要（原始报告见上列位置）：solution 与 alt 各后端 45 passed、canonical Vitest 10 passed、E2E 41 断言/17 图；baseline 33 failed/12 passed；incomplete 5 failed/40 passed；evade-1/2/3 分别 4/2/1 failed；前端 baseline 6 failed/4 passed、web-label 与 web-self-review 各 1 failed/9 passed；seed 500 行重放 0 错序；独立并发重放用例对 solution/alt 各重复 10 次全过。
- 从受审版到交付版：代码无变更（同一 commit `649b7845…`）。本文件与 `REVIEW_LOG.md` 是复审通过、交付提交之后新增的文档提交，不改变 `api/`、`web/`、`verifier/`、`solution/`、`alt/` 及既有 `evidence/` 测试输出。
- 重要边界：上述复审是独立 AI 审查，不是人类工程师签字，不能替代平台 AC3 的“verifier 由工程师独立设计复核”。AC3 的人类独立工程师复核尚未完成，待外部独立工程师按 [`REVIEW_LOG.md`](REVIEW_LOG.md) 末节复核并留痕；在取得该记录前，不将 AC3 表述为已满足。

## 4. AC 逐条证据（对应平台 5 条）

| AC | 判定 | 证据 |
|---|---|---|
| AC1 完整 FastAPI + React 题，说明/初始 workspace/参考解/verifier 齐全 | 满足（执行方自查） | `TASK.md`、`trajectory.md`、`api/`、`web/`、`solution/fix.patch`、`alt/fix.patch`、9 文件 45 例 verifier、seed 可重放、参考/alt 均 45 passed |
| AC2 环境独立启动且稳定复现 | 满足（执行方自查） | 独立 PostgreSQL 17.6 + Alembic + seed + uvicorn/Vite；`verifier/run.sh` 临时导出/建库/临时端口；两个正确实现全过；并发重放各 10 次通过；`npm ci` 185 packages |
| AC3 verifier 独立覆盖功能与回归（适用时交互） | 自动化覆盖已具备；第 2 轮独立 AI 复审 pass；**真人工程师独立复核待完成** | 后端黑盒 + 独立 SQL oracle；45 例含 C1–C6 和 seed；canonical 前端 10 例与 canonical Edge E2E 41 断言；候选工作区测试/config/package 不参与判分；全量结果见 evidence；第 2 轮独立复审见 §3.4 与 `REVIEW_LOG.md`；AC3 要求的人类独立工程师复核记录尚未取得（AI 审查不能替代真人签字） |
| AC4 不完整/规避失败、不同正确实现通过 | 满足（执行方自查） | solution（行锁）/alt（条件 UPDATE）45/45；baseline 33F/12P；evade-1 4F、evade-2 2F、evade-3 1F、incomplete 5F；web-label/web-self-review 前端 1F/9P 且 E2E 失败 |
| AC5 来源与授权说明 | 满足（执行方自查） | `SOURCES.md`、`evidence/versions.txt`、全合成数据、29 wheel 清单、无外部真实数据/凭证 |

## 5. 交付物逐项对照（平台【每题须含】+ 我方投标 12 项）

平台 description 的【每题须含】全部有物：任务说明（`TASK.md`）、初始 workspace（`api/` 15 Python 应用文件 + `web/` 11 业务 TS/TSX/CSS + 配置）、参考解（`solution/fix.patch`）、verifier（9 文件 45 例 + canonical 前端/E2E）、来源与授权（`SOURCES.md`）。平台 API 不提供投标原文，投标 12 项按第 1 轮所列核对存在性；本轮新增内容是对其质量修复：

| # | 交付物 | 当前证据 |
|---|---|---|
| 1 | TASK.md | `TASK.md`（含 17 画面判分说明、D1 时间戳约束、45/10/E2E 口径） |
| 2 | trajectory.md（2 轮） | `trajectory.md` |
| 3 | labkit 初始 workspace | `api/` 15 应用 Python + `web/` 11 业务 TS/TSX/CSS；seed 修复后 500 行可重放（不是投标概数 24/32，按实际） |
| 4 | 参考解 | `solution/fix.patch`、`solution/api.patch`、`solution/web.patch`，修改 5 个已有文件；D1 已修 |
| 5 | Alembic 迁移与 seed | `api/alembic/versions/0001_initial.py`、`api/seed.py`；`evidence/seed_replay.txt` 0|0 |
| 6 | 离线 wheel 清单 | `api/wheelhouse.txt`，29 个 CPython3.12/win_amd64 适用 wheel 文件名与 SHA-256（二进制不入 git） |
| 7 | solution/fix.patch | 已提交 `solution/fix.patch`（第 2 版，含 D1 修复） |
| 8 | verifier 8 文件 26 例 | 已超集扩充为 **9 个测试文件 45 例**；报告与 TASK 同步，不把旧数字冒充当前数字 |
| 9 | run.sh | `verifier/run.sh`（后端 + `run-web.sh`）；`verifier/run-web.sh` 与 `verifier/e2e_db.py` 支撑 canonical 前端/E2E |
| 10 | SOURCES.md | `SOURCES.md` |
| 11 | EVIDENCE.md | 本文件 |
| 12 | MANIFEST.sha256 | 根目录清单，重新生成并覆盖当前所有追踪文件；校验方法见 README |

补充：`verifier/web/canonical/`、`evidence/ui/readings/`、`evidence/evasion/{evade-1,evade-2,evade-3,incomplete,web-label,web-self-review}.patch`。实际业务源码仍为 26 个（15 Python + 11 TS/TSX/CSS）；参考解/alt 各修改 5 个已有文件，未为凑数增加空文件。

## 6. 已知取舍与诚实边界

- 实际运行环境是 Python 3.12.14、Node 24.22.3、PostgreSQL 17.6；未声称在 Python 3.13 / Node 22.23.4 运行过。依赖锁定版本与实测一致。
- 离线 wheel 是 29 个 wheel 的文件名/SHA-256 清单，不把二进制体积放入 git；`api/wheelhouse.txt` 顶部给出生成/离线安装命令。
- E2E 需要 `web/node_modules`（按 `package-lock.json` 安装）；独立 harness 使用真实临时数据库/API/Vite，不依赖手动先启动服务。手动 `npm run e2e` 默认仍用 8207/5273，可用 `LABKIT_WEB_BASE`/`LABKIT_EDGE` 覆盖。
- `verifier/run.sh` 在没有 `web/node_modules` 时会在网页阶段报错并退出，README/TASK 已写明先 `npm ci`；这不是测试跳过，也不会用 `allow_unchecked` 绕过。
- 第 2 轮独立复审（独立审查 Agent，AI）已于 2026-12-29T00:34:43+08:00 在受审 commit `649b7845a95d2b0524ce6e1e2378d408e1bf7953` 上 pass（0 缺陷），随后该 commit 已推送到 `main` 与 `review-p18719` 并作为平台交付提交；从受审版到交付版代码无变更。记录与证据索引见 [`REVIEW_LOG.md`](REVIEW_LOG.md)。
- 尚未完成：平台 AC3 要求的真人独立工程师复核与签批。第 2 轮复审由独立审查 Agent（AI）完成，不是人类工程师，不能替代真人复核；当前没有可公开的真人工程师复审记录，不伪造、不代签。待办步骤、命令与期望结果见 [`REVIEW_LOG.md`](REVIEW_LOG.md) 第 4 节。
