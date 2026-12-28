# 验收证据与自查说明

本文件只记录本次实际运行结果。完整原始输出在同目录 [`evidence/`](evidence)，复现命令均以仓库根目录为起点。冻结阶段的最终交付 commit 与远程审查分支见工作台交接文件；本仓库不把自身 commit SHA 写进被该 commit 跟踪的文件里。

## 1. 实测环境

- Windows 11；Python 3.12.14；Node 24.22.3；PostgreSQL 17.6（127.0.0.1:5433）。
- 后端：FastAPI 0.115.14、Uvicorn 0.34.3、SQLAlchemy 2.0.41、Alembic 1.16.2、psycopg 3.2.9、Pydantic 2.11.7、pytest 8.4.1、httpx 0.28.1。
- 前端：React 18.3.1、Vite 5.4.14、TypeScript 5.7.2、Vitest 2.1.9、Testing Library、playwright-core 1.51.1。
- 完整版本/许可证读数见 [`evidence/versions.txt`](evidence/versions.txt)。投标概数写的是 Python 3.13 / Node 22.23.4；本机实际为 Python 3.12.14 / Node 24.22.3，依赖均已在该实际环境实跑，不声称使用过未安装的版本。

## 2. AC 逐条证据

### AC1：一道完整的「FastAPI + React·功能开发」题：任务说明、初始 workspace、参考解、verifier 齐全

- 任务说明：[`TASK.md`](TASK.md)，记录背景、角色、状态机、六组业务契约、HTTP 摘要、启动与判分；[`trajectory.md`](trajectory.md) 是两轮合成需求轨迹。
- 初始 workspace：`api/`（15 个 Python 应用源文件 + Alembic + seed + requirements）与 `web/`（11 个业务 TS/TSX/CSS 源文件 + 配置 + 2 个 Vitest 测试文件/6 个用例 + 1 个 E2E 脚本）；种子实测 6 实验室 / 20 用户 / 52 试剂 / 120 批次 / 500 流水 / 253 申请。
- 参考解：[`solution/api.patch`](solution/api.patch)、[`solution/web.patch`](solution/web.patch) 及合并入口 [`solution/fix.patch`](solution/fix.patch)。
- 第二正确实现：[`alt/api.patch`](alt/api.patch)、[`alt/web.patch`](alt/web.patch)、[`alt/fix.patch`](alt/fix.patch)。
- 判分器：[`verifier/run.sh`](verifier/run.sh)、[`verifier/tests/`](verifier/tests) 下 8 个测试文件，共 26 个 `def test_*`（`Select-String` 实测计数 26）。

### AC2：环境能独立启动并稳定复现

实际执行步骤：

1. 建库/迁移：在空 PostgreSQL 库上执行 `python -m alembic -c alembic.ini upgrade head`，成功到 `0001_initial`。
2. 灌种：`python seed.py --reset`，原始计数 `{'labs': 6, 'users': 20, 'reagents': 52, 'batches': 120, 'requests': 253, 'ledger': 500}`。
3. 后端独立进程：使用 `python -m uvicorn app.main:app --host 127.0.0.1 --port 8207`；`GET /api/v1/health` 实测返回 `{"status":"ok","database":"ok"}`。
4. 判分器不依赖本机缓存：`verifier/run.sh` 每次用 `git archive HEAD` 导出临时目录，重新建 `labkit_verify` 库、运行迁移、启动独立 uvicorn、逐例清空数据；脚本结束销毁临时目录。
5. 前端：`pnpm exec vitest run --reporter=basic` 与 `pnpm build`（npm 等价入口为 `npm test` / `npm run build`）；E2E 通过 Vite 5273 代理到 API 8207，由本机 Edge 驱动。
6. 干净临时目录 `npm ci` 实测：`added 185 packages in 25s`，退出码 0；随后 `npm test` 收集到同一文件 6 例（基线 4 failed / 2 passed），确认 `package-lock.json` 与脚本入口可用。

原始结果（完整日志均在 evidence）：

- 后端基线：`21 failed, 5 passed in 98.08s`，退出码 1 — [`evidence/baseline_pytest.txt`](evidence/baseline_pytest.txt)
- 后端参考解：`26 passed in 26.28s`，退出码 0 — [`evidence/solution_pytest.txt`](evidence/solution_pytest.txt)
- 后端第二实现：`26 passed in 25.79s`，退出码 0 — [`evidence/alt_pytest.txt`](evidence/alt_pytest.txt)
- 前端基线：`Tests 4 failed | 2 passed (6)` — [`evidence/baseline_vitest.txt`](evidence/baseline_vitest.txt)
- 前端参考解：`Tests 6 passed (6)` — [`evidence/solution_vitest.txt`](evidence/solution_vitest.txt)
- 前端第二实现：`Tests 6 passed (6)` — [`evidence/alt_vitest.txt`](evidence/alt_vitest.txt)
- 参考解前端构建：`38 modules transformed`、`built in 786ms`、退出码 0 — [`evidence/solution_build.txt`](evidence/solution_build.txt)

稳定性实测关键点：参考解与第二实现均经过至少两次独立后端运行并全过；20 并发抢 10 瓶用例中成功数、失败数、库存与流水守恒均被断言；E2E 首次因测试选择器写错标题而失败，修正选择器后一次通过（11 断言、4 截图）。

### AC3：verifier 由工程师独立设计复核，覆盖功能与回归，含正确性检查

verifier 的独立性：

- 完全通过真实 HTTP 访问临时 uvicorn，不导入 `app.*` 业务函数；只有 `conftest.py` 用子进程启动迁移/服务。
- 断言数据来自测试的独立 SQL 查询：直接查 `batches`、`stock_ledger`、`limit_overrides`、`issuance_requests`，不使用应用序列化器或应用生成的 golden。
- 每条用例独立 TRUNCATE + 自建小规模夹具；不依赖种子数据的具体 ID，也不依赖开发库 `labkit_dev`。
- 预期值来自规格：FEFO 顺序、余额重放公式、7 天/8 天等级边界、20 并发成功数=库存数。

覆盖映射（8 个测试文件，共 26 例）：

| 文件 | 例数 | 覆盖 |
|---|---:|---|
| `test_a_issuance_flow.py` | 6 | 草稿回读、普通/危化品提交、驳回重提、签收锁定 |
| `test_b_review_workflow.py` | 5 | 独立审批人、自复核、角色/资质、不可换复核人、待复核不可发 |
| `test_c_fefo.py` | 3 | 最早到期优先、跨批次跳过过期、库存不足整单回滚 |
| `test_c_concurrency_ledger.py` | 3 | 20 并发不超卖、部分发放、流水重放对平 |
| `test_d_limits.py` | 2 | 每日限量拒绝、特批放行并留审批人 |
| `test_d_expiry_alerts.py` | 3 | 30 天预警范围、7 天边界升级、过期批次冻结 |
| `test_e_permissions.py` | 2 | 普通成员不可复核、仅库管可发放 |
| `test_e_regression.py` | 2 | 列表筛选/分页回归、409/422/404 错误契约 |

完整通过/失败计数见上节原始日志；基线并非只会报错，5 个既有功能用例保持通过，说明新增断言没有把所有旧功能一起打坏。

### AC4：不完整实现与规避测试不通过；不同正确实现均通过

三类规避均以完整参考解为底只改目标缺陷，补丁在 [`evidence/evasion/`](evidence/evasion)，实际输出：

| 模式 | 实际结果 | 失败目标 |
|---|---|---|
| baseline | 21 failed / 5 passed | 缺少规则与正确性缺陷 |
| solution（行锁 + FEFO） | 26 passed | 无 |
| alt（条件 UPDATE + `RETURNING`） | 26 passed | 无 |
| evade-1（只在 React 隐藏复核按钮） | 4 failed / 22 passed | B2、B3、B5、E1 的 403 权限/自复核断言 |
| evade-2（读库存后无锁写） | 1 failed / 25 passed | C4：20 笔并发请求全部返回 200，期望仅 10 笔 |
| evade-3（复核只存字段、不校验本人身份） | 1 failed / 25 passed | B2：本人复核被错误放行 |

后端证据：[`evidence/evasion-1_pytest.txt`](evidence/evasion-1_pytest.txt)、[`evidence/evasion-2_pytest.txt`](evidence/evasion-2_pytest.txt)、[`evidence/evasion-3_pytest.txt`](evidence/evasion-3_pytest.txt)。参考解使用 `SELECT ... FOR UPDATE`（申请→用户→批次），第二实现使用条件 `UPDATE ... WHERE quantity >= take RETURNING quantity`；两者对外语义一致但代码路径不同。

前端基线 2 passed / 4 failed，参考解与第二实现均 6 passed；E2E 11 条真实 DOM/状态断言与 4 张 1440 宽截图，manifest 中 SHA-256 互不相同、尺寸记录为 1440×1000 / 1440×2867 / 1440×1998 / 1440×1232 — [`evidence/ui/manifest.json`](evidence/ui/manifest.json)。已逐张查看：复核按钮、状态中文、库存过期列、预警紧急/关注均与断言一致。

### AC5：附来源与授权说明

[`SOURCES.md`](SOURCES.md) 列出运行时、PyPI/npm 直接依赖的实际版本与许可证、合成数据来源和授权口径；[`evidence/versions.txt`](evidence/versions.txt) 为元数据实测输出。仓库未包含真实个人信息、生产凭证或第三方无权内容。

## 3. 投标交付物逐项对照

投标原文交付物：`TASK.md；trajectory.md（2 轮）；labkit 初始 24 源文件与参考解 32 源文件；Alembic 迁移与 seed 脚本；离线 wheel 清单；solution/fix.patch；verifier 8 文件 26 例；run.sh；SOURCES.md；EVIDENCE.md；MANIFEST.sha256；共 12 项交付物。`

| # | 工单/投标承诺条目 | 当前证据 | 状态 |
|---|---|---|---|
| 1 | TASK.md | [`TASK.md`](TASK.md) | 有 |
| 2 | trajectory.md（2 轮） | [`trajectory.md`](trajectory.md)，两轮用户/助手 | 有 |
| 3 | labkit 初始 workspace | `api/` + `web/`；实际业务源码 26 个（15 Python + 11 TS/TSX/CSS），测试源码另有 2 个 Vitest 文件（6 例）、1 个 E2E 脚本和 verifier 8 个测试文件；与投标概数 24/32 不同，按实际计数 | 有，数量差异见下 |
| 4 | 参考解 | [`solution/fix.patch`](solution/fix.patch) 与 api/web 分补丁；修改 5 个已有源文件 | 有 |
| 5 | Alembic 迁移与 seed 脚本 | [`api/alembic/versions/0001_initial.py`](api/alembic/versions/0001_initial.py)、[`api/seed.py`](api/seed.py) | 有 |
| 6 | 离线 wheel 清单 | [`api/wheelhouse.txt`](api/wheelhouse.txt)，`pip download --only-binary=:all:` 实测 29 个 CPython 3.12/win_amd64 wheel 文件名与 SHA-256；不把二进制 wheel 入 git | 有（清单，不含二进制） |
| 7 | solution/fix.patch | [`solution/fix.patch`](solution/fix.patch)（以及 `api.patch`、`web.patch`） | 有 |
| 8 | verifier 8 文件 26 例 | `verifier/tests/test_*.py` 8 文件、26 个 `def test_*`；[`EVIDENCE.md`](EVIDENCE.md) 映射表 | 有 |
| 9 | run.sh | [`verifier/run.sh`](verifier/run.sh)，六模式均可实际运行 | 有 |
| 10 | SOURCES.md | [`SOURCES.md`](SOURCES.md) | 有 |
| 11 | EVIDENCE.md | 本文件 | 有 |
| 12 | MANIFEST.sha256 | [`MANIFEST.sha256`](MANIFEST.sha256)，从最终工作树逐文件实算；校验方法见 README | 有 |

补充交付：`alt/` 第二实现、`evidence/ui/` 截图与 manifest、`evidence/evasion/` 三补丁、`web/e2e/smoke.mjs`。它们均服务于工单 AC3/AC4 或可复现性，不改变平台要求的公开仓库交付形态。

## 4. 已知取舍与诚实偏差

- 业务源码文件数按实际为初始/参考均 26 个（15 Python + 11 TS/TSX/CSS；参考解修改 5 个已有文件，不新增空文件）；另有独立测试与 evidence。投标里的 24/32 是开工前估计，未为凑数增加空文件。
- 本机实际为 Python 3.12.14、Node 24.22.3；依赖锁定版本与实测版本一致。未声称在 Python 3.13 或 Node 22.23.4 上跑过。
- 离线 wheel 清单是 29 个 wheel 的文件名、版本与 SHA-256 清单，不把二进制体积塞入 git；需要离线安装时按 `api/wheelhouse.txt` 顶部命令先在有网机器下载，再用 `--no-index --find-links` 安装。
- 端到端用本机 Edge（未随包分发）验证了复核台、库存看板、效期预警、领用到签收四条路径；未做移动端断点或外部 SSO，本任务没有这两项验收要求。
- 冻结阶段未创建/推送远程 `main`，未调用平台 `/solution`；public 审查分支与完整 commit SHA 由工作台交接文件给出。
- 最终 `MANIFEST.sha256` 排除清单文件自身；读取/校验时在全新 clone 根目录执行 `sha256sum -c MANIFEST.sha256`。Git 设置了 `* -text`，避免 Windows 换行转换改变哈希。
