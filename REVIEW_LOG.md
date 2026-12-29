# 复审记录：第 2 轮独立审查与 AC3 人工复核状态

本记录对应平台交付 commit `649b7845a95d2b0524ce6e1e2378d408e1bf7953`（`main` 与 `review-p18719` 同一 commit）。记录分两部分：已经完成的第 2 轮独立复审（独立审查 Agent，AI），以及 AC3 要求的真人独立工程师复核（尚未完成）。

## 1. 第 2 轮独立复审（已完成，AI 独立审查员）

| 项 | 内容 |
|---|---|
| 受审任务 | ClawHunt 18719 · labkit 试剂领用与危化品管控题包（FastAPI + React） |
| 受审版本（commit） | `649b7845a95d2b0524ce6e1e2378d408e1bf7953` |
| 受审交付文件 SHA-256 | `af305381caeb1ca2033006ac06ab25ebd65f7c6659c4b139be4e837d94683318`（工作台 `delivery.json`） |
| 复核日期 | 2026-12-29T00:34:43+08:00 |
| 复核执行者 | 工作台独立审查 Agent（AI；与实现方/执行方不同会话、不同上下文，非实现方；人员/模型标识脱敏） |
| 结论 | **PASS**，0 项缺陷 |
| 复审范围 | 第 1 轮 7 项缺陷 D1–D7 的修复是否成立；两套正确实现、基线、三类规避、不完整实现、前端 canonical 与 E2E、seed 重建与并发重放的独立复现 |
| 从受审版到平台交付版 | 无变更：同一 commit `649b7845…` 在复审 pass 后推送到 `main` 与 `review-p18719` 并提交交付；交付正文与交付记录写的是该 commit |

独立审查员自己运行的原始结果（原样摘录自工作台第 2 轮 `review.md`）：

```text
verifier/run.sh solution:
  45 passed in 155.10s (0:02:35)
  === canonical vitest ===
  Tests  10 passed (10)
  === canonical Playwright Edge E2E ===
  {"result":"passed","assertions":41,"screenshots":17}
  === web summary: vitest=0 e2e=0 ===
  === summary: backend=0 frontend_e2e=0 ===

后端 45 例逐实现复跑:
  baseline     33 failed, 12 passed
  solution     45 passed
  alt          45 passed
  incomplete   5 failed, 40 passed（失败 A7、C5、C6、D3、D4）
  evade-1      4 failed, 41 passed
  evade-2      2 failed, 43 passed
  evade-3      1 failed, 44 passed

前端 canonical Vitest:
  baseline            6 failed | 4 passed (10)
  solution            10 passed (10)
  web-label           1 failed | 9 passed (10)
  web-self-review     1 failed | 9 passed (10)

seed 重放: mismatched_rows=0, mismatched_batches=0（500 行/120 批）
并发重放: solution 10/10, alt 10/10（20 个申请并发领同一批 10，按 created_at,id 重放 balance_after）
```

证据位置：

- 工作台交付记录：`review.json`、`review.md`（第 2 轮）、`review-tmp/` 下第 2 轮原始输出（`formal2_run_solution.txt`、`r2_delivered_*.txt`、`r2_web_*.txt`、`r2_r16_*_loops.txt` 等）；第 1 轮 fail 报告保留在 `history/review-r1-*`。
- 本仓库：`evidence/solution_verifier.txt`、`evidence/alt_verifier.txt`、`evidence/baseline_verifier.txt`、`evidence/evade-{1,2,3}_verifier.txt`、`evidence/incomplete_verifier.txt`、`evidence/web-label_verifier.txt`、`evidence/web-self-review_verifier.txt`、`evidence/d1_solution_concurrency_loops.txt`、`evidence/d1_alt_concurrency_loops.txt`、`evidence/seed_replay.txt`、`evidence/ui/manifest.json`。

**边界说明**：以上是独立 AI 审查，不是人类工程师签字。它证明交付在自动化层面可复现，但不替代 AC3 所要求的外部工程师独立复核（见第 4 节）。

## 2. 四项重点覆盖与证据索引

### 2.1 同人不得复核

- 规格：`TASK.md` C2（申请人复核本人返回 403 `self_review_forbidden`；后端校验角色、资质与申请人身份；前端对本人显示“不能复核本人申请”且不渲染通过/驳回按钮）。
- 后端用例：`verifier/tests/test_b_review_workflow.py::test_b2_reviewer_cannot_review_own_request`；相关：`test_b4_recorded_review_cannot_be_replaced`、`test_b6_partially_issued_request_keeps_recorded_reviewer`。
- 规避与负例：`evade-3`（只存复核人不验本人）后端 1 failed/44 passed；`web-self-review`（本人仍可点复核）后端 45 passed 但前端 Vitest 1 failed/9 passed 且 E2E 在本人复核提示断言失败。
- 前端/E2E：`verifier/web/canonical/App.spec.tsx` 本人复核提示断言；`evidence/ui/03-review-self-blocked.png`、`evidence/ui/04-review-nonqualified.png`。
- 原始输出：`evidence/evade-3_verifier.txt`、`evidence/web-self-review_verifier.txt`、`evidence/solution_verifier.txt`、`evidence/alt_verifier.txt`。

### 2.2 过期批次排除

- 规格：`TASK.md` C3（FEFO 只使用 `quantity>0` 且 `expiry_date >= 今天(UTC)` 的批次；过期批次冻结，不参与可用库存，发放时跳过）、C5（预警只含 `[today, today+horizon_days]` 内的正库存批次，过期与范围外批次不出现）。
- 后端用例：`test_c_fefo.py::test_c1_issue_uses_earliest_expiry_not_lowest_batch_id`、`test_c2_cross_batch_deduction_skips_expired_batches`、`test_c3_insufficient_eligible_stock_rolls_back_the_whole_request`、`test_c4_equal_expiry_dates_use_lowest_batch_id`；`test_d_expiry_alerts.py::test_d3_expiry_warning_lists_only_positive_stock_within_thirty_days`、`test_d5_expired_batch_is_frozen_and_never_issued`；`test_e_regression.py::test_e5_inventory_splits_available_and_expired_quantities`。
- 前端/E2E：`evidence/ui/16-inventory.png`（库存可用/过期拆分）、`evidence/ui/17-expiry-alerts.png`（效期预警紧急/关注）。
- 原始输出：`evidence/solution_verifier.txt`、`evidence/alt_verifier.txt`、`evidence/ui/manifest.json`、`evidence/ui/readings/`。

### 2.3 并发扣减不超卖

- 规格：`TASK.md` C3（20 个申请并发领同一批次且总量大于库存时，成功数恰等于可发库存，其余 409 `insufficient_stock`；不得扣成负数；流水按 `created_at,id` 重放每一步等于 `balance_after`；可用行锁或条件 UPDATE）。
- 后端用例：`test_c_concurrency_ledger.py::test_c4_twenty_concurrent_issues_do_not_oversell`、`test_c6_ledger_replay_reconciles_every_batch`、`test_c8_concurrent_issue_of_same_request_happens_once`、`test_c9_concurrent_daily_limit_is_shared_across_requests`；重放断言见 `verifier/tests/support.py::assert_ledger_replay`。
- 两套实现：`solution/fix.patch` 使用 `SELECT … FOR UPDATE` 行锁并在持锁后取 `clock_timestamp()`；`alt/fix.patch` 使用条件 `UPDATE … WHERE quantity >= take RETURNING quantity`。`evidence/d1_solution_concurrency_loops.txt` 与 `evidence/d1_alt_concurrency_loops.txt` 各连续 10 次并发用例通过。
- 规避：`evade-2`（读库存后无锁写）后端 2 failed/43 passed（C4 与 C9 均出现多笔 200）；`incomplete` 后端 5 failed/40 passed。
- seed 流水：`evidence/seed_replay.txt` 显示 500 行/120 批重放 `0|0`。
- 原始输出：`evidence/solution_verifier.txt`、`evidence/alt_verifier.txt`、`evidence/evade-2_verifier.txt`、`evidence/incomplete_verifier.txt`。

### 2.4 前端回归

- 规格：`TASK.md` C1/C6（状态中文文案、复核台权限提示、列表筛选/上下页/保存草稿/提交、发放与签收入口、三类错误文案）；`verifier/web/canonical/` 保存 canonical 测试、配置与 lock，`verifier/run-web.sh` 从 `git archive HEAD` 导出后恢复 canonical 副本，工作区测试与配置不能绕过判分。
- canonical Vitest：10 例（`verifier/web/canonical/App.spec.tsx`），含中文标签不含拉丁字母且接口编码保持小写的防回归断言。
- E2E：41 条断言、17 张截图，`evidence/ui/manifest.json` 记录 caption/尺寸/实算 SHA-256/渲染文本读数，17 个截图 SHA 互异，17 份渲染文本读数剥离合成分码后拉丁词扫描全空。
- 区分度：baseline 前端 6 failed/4 passed、E2E 首个待复核中文标签断言失败；solution 与 alt 各 10 passed、E2E 41 断言/17 图；web-label 与 web-self-review 各 1 failed/9 passed 且 E2E 失败。
- 原始输出：`evidence/baseline_verifier.txt`、`evidence/solution_verifier.txt`、`evidence/alt_verifier.txt`、`evidence/web-label_verifier.txt`、`evidence/web-self-review_verifier.txt`、`evidence/e2e.txt`、`evidence/solution_build.txt`。

## 3. 从受审版到交付版及后续文档提交的变更

- 受审版 → 平台交付版：**无变更**。受审 commit 与平台提交交付的代码 commit 都是 `649b7845a95d2b0524ce6e1e2378d408e1bf7953`；交付正文在复审 pass 后提交。
- 受审版 → 本记录所在 docs 提交（`REVIEW_LOG.md` 新增、`EVIDENCE.md` 更新、`README.md` 目录/状态行更新、`MANIFEST.sha256` 重算）：仅文档与清单变化；`api/`、`web/`、`verifier/`、`solution/`、`alt/` 与既有 `evidence/` 测试输出与 `649b7845…` 逐字节相同。可用 `git diff --stat 649b7845..HEAD` 核对。

## 4. AC3 外部独立工程师复核（待完成，需真人）

- 事实依据：平台 `acceptance_criteria` AC3 明文“verifier 由工程师独立设计复核，覆盖功能与回归，含正确性检查，适用时含性能/交互”；买家消息 #6196 要求补充当前交付对应的“独立工程师复审记录，标明受审版本、复核日期、结果和证据位置，覆盖同人不得复核、过期批次排除、并发扣减不超卖及前端回归。如果已完成，请直接指出记录及从受审版到交付版的变更，人员可脱敏。”
- 当前状态：**尚未取得独立人类工程师的复核记录或签批**。第 2 轮复审由独立审查 Agent（AI）完成，不是人类工程师，不能替代 AC3 的真人独立复核；执行方不伪造、不代签。
- 需要外部独立工程师完成的事项：
  1. 使用未参与本次实现、非 AI 的工程师身份；匿名 clone 公开仓库并 checkout `main`（代码与 verifier 与受审 commit `649b7845…` 相同），核对 `sha256sum -c MANIFEST.sha256` 全通过。
  2. 审阅 `TASK.md` C1–C6 与 verifier 的对应关系，重点确认四项：同人不得复核、过期批次排除、并发扣减不超卖、前端回归；确认不完整实现与规避实现会失败、两套正确实现均通过。
  3. 亲自复跑（环境与命令见 `EVIDENCE.md` §3.1/§3.2）：`bash verifier/run.sh solution` 期望后端 45 passed、canonical Vitest 10 passed、E2E 41 断言/17 图、`summary backend=0 frontend_e2e=0`；同法 `bash verifier/run.sh alt` 期望同结果。可选复跑 baseline/incomplete/evade-1..3/web-label/web-self-review 核对区分度。
  4. 产出一份可公开的复核记录，至少包含：复核人（可脱敏为角色/资质，如“外部独立工程师（非实现方）”）、日期、受审 commit、审阅的文件、实际执行的命令与输出摘要、发现的问题（如有）、结论（通过/不通过）与签批。记录可提交为仓库新文件（例如 `REVIEW_LOG_AC3.md`）或在平台交付/订单消息中给出可访问位置。
  5. 只有在上述真人工程师记录完成后，才可在 `EVIDENCE.md` / 交付说明中把 AC3 标记为满足并引用该记录。
- 当前不能提供的：真人工程师姓名与签批。若平台/客户书面接受 AI 独立复核替代人类工程师复核，请给出该书面确认，届时可引用本记录第 1–3 节作为技术证据。
