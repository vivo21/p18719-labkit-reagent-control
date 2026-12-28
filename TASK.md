# 任务：实验室试剂领用与危化品双人复核（FastAPI + React）

## 一、背景

`labkit` 是高校实验室的试剂领用应用，已经有草稿、申请列表、试剂目录、库存看板、基础发放和统计流水。现有代码能完成“普通试剂从草稿提交后直接发放”的顺路流程，但安全与库存规则存在实质缺口：

1. 危化品提交后也被直接置为可发放，没有独立复核；“复核”接口不检查角色、资质或申请人身份，驳回后也不能修改重提。
2. 发放按批次编号扣减，而不是先到期先出；过期批次也能出库；扣减没有并发保护，20 单同时领同一批次会把库存扣成负数。
3. 每日限量没有在后端汇总校验，也没有特批记录；效期预警把已过期和七天内到期的批次都标成同一种“关注”。
4. 申请人签收后申请仍可被修改；草稿保存后列表迁移问题、状态文案错配、本人可点复核按钮、错误提示泛化、签收入口缺失等前端问题也存在。

本任务要在既有工程里补齐**领用状态机、危化品双人复核、FEFO 批次扣减与并发安全、每日限量及特批、效期预警/过期冻结、前端联动**。已有列表筛选、分页、试剂目录、库存看板和草稿保存必须继续可用。技术栈固定为 FastAPI + SQLAlchemy 2 + Alembic + psycopg 3 与 React 18 + Vite 5 + TypeScript 5。

## 二、身份与基础约定

- 这是独立的训练/评测工程，不接真实 SSO。所有需要身份的业务接口读取请求头 `X-User-Id`，值为 `users.id`；缺失或用户不存在返回 401 `unauthenticated`。`GET /api/v1/users`、`GET /api/v1/health` 为只读公开接口。
- 角色只有 `member`（普通成员）、`storekeeper`（库管）、`approver`（审批人）。只有 `role=approver` 且 `qualified_reviewer=true` 的审批人具复核资质；库管不能复核，普通成员不能发放。
- 材料全部为合成数据，不提交任何真实人员、实验室、批次或生产凭证。
- 下列“第 N 天”统一按 UTC 日期计算，服务端以请求当时的 UTC 日期和当日 `[00:00, 次日00:00)` 的流水汇总为准。

## 三、状态机

申请状态只使用以下六个英文值，界面显示为对应中文：

| 值 | 中文 | 含义 |
|---|---|---|
| `draft` | 草稿 | 可编辑、可提交 |
| `pending_review` | 待复核 | 含危化品，等待另一名具资质审批人 |
| `approved` | 待发放 | 普通试剂提交后直接进入，或危化品复核通过 |
| `partially_issued` | 部分发放 | 已发放一部分，仍有剩余申请量 |
| `issued` | 已发放 | 申请量全部发放 |
| `received` | 已签收 | 申请人已签收，终态 |

允许的迁移：

- 普通试剂：`draft --submit--> approved`；危化品：`draft --submit--> pending_review`。
- 危化品：`pending_review --复核通过--> approved`；`pending_review --复核驳回--> draft`。
- 发放：`approved --部分发放--> partially_issued`，`approved/partially_issued --全部发完--> issued`。
- 签收：`issued --签收--> received`。
- 进入 `received` 后，任何修改、提交、复核、特批、发放、再次签收都返回 409 `request_locked`，数据不得变化。

## 四、功能要求

### C1 草稿、提交与驳回重提

- `POST /api/v1/requests` 创建 `draft`，申请人取当前用户；返回 201 和完整申请。明细至少一项、同一申请内试剂不得重复，否则 422。
- `PATCH /api/v1/requests/{id}` 只允许申请人修改 `draft`；可替换 `items` 或修改 `note`。申请单非草稿返回 409 `invalid_transition`，非本人返回 403 `requester_only`。
- `POST /api/v1/requests/{id}/submit` 只允许申请人提交 `draft`。含任意危化品明细时状态必须为 `pending_review`，否则为 `approved`；提交时清空上一次的复核人、复核时间和驳回原因。非草稿重复提交返回 409。
- 危化品复核驳回必须回到 `draft`，保存 `reviewed_by`、`reviewed_at` 和非空 `rejection_reason`；申请人修改后可重新提交，并须由具资质审批人重新复核。

### C2 双人复核

- `POST /api/v1/requests/{id}/review` 请求体 `{"decision":"approve"|"reject","comment":"..."}`，只处理 `pending_review`。
- 审批人必须 `role=approver` 且 `qualified_reviewer=true`，且不能是申请人。非具资质者（含普通成员、库管、无资质审批人）返回 403 `reviewer_not_qualified`；申请人复核本人返回 403 `self_review_forbidden`。
- `approve` 后状态变 `approved`，记录 `reviewed_by` 与 `reviewed_at`；`reject` 后按 C1 回到 `draft`。
- 已经记录复核的申请（`approved`、`partially_issued`、`issued` 且 `reviewed_by` 非空）不能更换复核人：再次调用返回 409 `review_already_recorded`，原 `reviewed_by` 不变；不在待复核队列且没有复核记录的其他状态返回 409 `invalid_transition`（`received` 用 `request_locked`）。
- 危化品 `pending_review` 时不能发放。`POST /api/v1/requests/{id}/issue` 在待复核状态返回 409 `invalid_transition`。

### C3 FEFO、并发与流水

- 发放只允许 `storekeeper`，申请必须为 `approved` 或 `partially_issued`。其他角色 403 `storekeeper_required`；其他状态 409 `invalid_transition`。
- `POST /api/v1/requests/{id}/issue` 可不带请求体，表示发放所有剩余明细；也可带 `{"items":[{"reagent_id":...,"quantity":...}]}` 只发放指定数量，用于部分发放。指定数量必须为正整数、试剂属于本申请且不超过剩余量，否则 422。
- 每个试剂必须按批次 `expiry_date` 升序、`id` 升序（FEFO）扣减；仅使用 `quantity>0` 且 `expiry_date >= 今天(UTC)` 的批次。过期批次冻结，不参与可用库存。
- 单次发放是一个数据库事务。任一明细的可用库存不足时返回 409 `insufficient_stock`（`detail.reagent_id` 指向不足的试剂），整个申请本次所有明细、批次余额与流水都回滚；不得把批次扣成负数。
- 并发 20 个申请同时领同一批次且总量大于库存时，成功发放的申请数必须恰好等于可发库存，其余返回 409 `insufficient_stock`；最终库存不得为负，流水条数、流水扣减合计与成功发放数量对平。可用行锁或条件 `UPDATE` 等任一正确方案，但必须保证并发安全。
- 每次扣减写入 `stock_ledger`：`delta` 为负的实发数量，`balance_after` 为扣减后的批次余额，记录 `request_id/reagent_id/batch_id/actor_id/created_at`。`created_at` 必须在取得该批次写锁（或完成条件 UPDATE）之后取得，使并发下 `created_at,id` 的顺序与真实扣减顺序一致。对每个批次有 `initial_quantity + sum(delta) = quantity`，按 `created_at,id` 顺序从 `initial_quantity` 重放，每一步都应等于对应 `balance_after`。
- 明细全部发完状态为 `issued`，否则 `partially_issued`；部分发放必须持久化 `issued_qty`，之后可继续发放剩余量。已全部发完再发放返回 409。

### C4 每日限量与特批

- 每日限量按“同一申请人 + 同一试剂 + 当前 UTC 日”汇总已发数量，数据来自当日 `stock_ledger` 的扣减合计；不是按单据或按界面拦截。
- 当“当日已发 + 本次发放数量”超过该试剂 `daily_limit` 时，发放返回 409 `daily_limit_exceeded`（含 `detail.reagent_id`），不得扣减批次、不得写流水。
- 具资质的 `approver`（不能是申请人）可调用 `POST /api/v1/requests/{id}/limit-overrides`，请求体 `{"reagent_id":...,"approved_quantity":...,"comment":"..."}`，返回 201 与更新后的申请。仅 `approved/partially_issued` 可特批；该试剂必须在本申请中；`approved_quantity` 不得超过申请数量；每张申请每个试剂只允许一条特批。特批须持久化 `approver_id/approved_quantity/comment/created_at`。
- 超限发放时，若存在该申请该试剂的特批，且本次发放前累计已发加本次数量不超过 `approved_quantity`，允许发放；否则 `daily_limit_exceeded`。未超限时不需要特批。

### C5 效期预警与过期冻结

- `GET /api/v1/alerts/expiry?horizon_days=30` 任意已认证用户可读。`horizon_days` 默认 30，范围 1–90，否则 422。
- 返回 `{"today":"YYYY-MM-DD","horizon_days":N,"items":[...]}`。`items` 只含 `quantity>0` 且 `expiry_date` 在 `[today, today+horizon_days]` 的批次；已过期批次和范围外批次不出现在预警中。
- 每行含 `batch_id/reagent_id/reagent_code/reagent_name/lot_no/expiry_date/days_left/quantity/severity`，其中 `days_left = expiry_date - today` 的整数天数；`days_left <= 7` 为 `critical`，否则为 `warning`。按 `expiry_date,id` 升序。
- 过期批次在发放中一律被跳过；若因此可用库存不足，返回 409 `insufficient_stock`，过期批次数量不变。

### C6 查询回归与 React 联动

- `GET /api/v1/requests` 保留 `status/requester_id/lab_id/page/page_size`（页码从 1 开始，`page_size` 1–100，默认 20）的筛选和分页；排序 `created_at DESC, id DESC`；响应含 `items,total,page,page_size,has_next`，翻页不得重复或漏单。
- `GET /api/v1/reagents`、`GET /api/v1/users`、`GET /api/v1/inventory` 保持可用。库存看板的 `available_quantity` 只计未过期可用量，`expired_quantity` 单列。
- 业务冲突统一用 409，带 `{"detail":{"code":"...","message":"..."}}`；校验错误用 422；缺失申请 404 `request_not_found`；权限失败 403。
- 前端状态文案必须是：`draft` 草稿、`pending_review` 待复核、`approved` 待发放、`partially_issued` 部分发放、`issued` 已发放、`received` 已签收。
- 复核台对普通成员、无资质审批人显示“仅具资质审批人可复核”，对申请人本人显示“不能复核本人申请”，且不渲染“通过/驳回”按钮。
- 领用申请页保留状态筛选、上下页、保存草稿、提交；库管只对 `approved/partially_issued` 显示“发放”，申请人对 `issued` 显示“签收”。错误提示将 `daily_limit_exceeded` 显示为“超过每日限量，需特批”，`insufficient_stock` 显示为“可用库存不足”，`request_locked` 显示为“申请已锁定”。

## 五、HTTP 契约摘要

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/health` | 健康检查，含数据库探活 |
| GET | `/api/v1/users` | 合成用户目录 |
| GET | `/api/v1/reagents` | 试剂分页目录 |
| GET | `/api/v1/inventory` | 库存与批次可用量 |
| GET | `/api/v1/alerts/expiry` | 效期预警 |
| GET/POST | `/api/v1/requests` | 列表 / 创建草稿 |
| GET/PATCH | `/api/v1/requests/{id}` | 详情 / 修改草稿 |
| POST | `/api/v1/requests/{id}/submit` | 提交申请 |
| POST | `/api/v1/requests/{id}/review` | 危化品复核 |
| POST | `/api/v1/requests/{id}/limit-overrides` | 限量特批 |
| POST | `/api/v1/requests/{id}/issue` | 发放（全量或指定部分） |
| POST | `/api/v1/requests/{id}/receive` | 申请人签收 |

申请响应至少包含：`id,requester_id,requester_name,lab_id,lab_name,status,note,created_at,submitted_at,reviewed_by,reviewed_at,rejection_reason,issued_at,received_at,signed_by,items,limit_overrides`；明细含 `reagent_id,reagent_code,reagent_name,is_hazardous,requested_qty,issued_qty,remaining_qty`。

## 六、工程与数据

- 初始后端在 `api/`：FastAPI 0.115.14、SQLAlchemy 2.0.41、Alembic 1.16.2、psycopg 3.2.9、Pydantic 2.11.7；连接串只从环境变量 `LABKIT_DATABASE_URL` 读取，不在源码中保存生产凭证。
- 初始前端在 `web/`：React 18.3.1、Vite 5.4.14、TypeScript 5.7.2、Vitest 2.1.9、Testing Library；`playwright-core` 用于 Edge 端到端证据脚本。
- 种子固定 `SEED=20261227`，由 `api/seed.py --reset` 生成：6 个实验室、20 名用户（13 名成员、4 名库管、3 名具资质审批人）、40 种普通试剂 + 12 种危化品、120 个批次、500 条历史流水（另有 3 张当前演示申请）。所有姓名、机构、试剂名、批号与流水均为合成，不含真实数据。
- PostgreSQL 实测版本 17.6。`alembic upgrade head` 建表，种子与迁移都可重复执行。

## 七、启动与判分

在仓库根目录：

```bash
python -m pip install -r api/requirements.txt

# 设 LABKIT_DATABASE_URL 为本机 PostgreSQL 的 psycopg 连接串
cd api
python -m alembic -c alembic.ini upgrade head
python seed.py --reset
python -m uvicorn app.main:app --host 127.0.0.1 --port 8207
```

另开终端启动前端（Node 20+）：

```bash
cd web
npm ci
npm run dev
```

后端 `http://127.0.0.1:8207`，前端 `http://127.0.0.1:5273`；Vite 将 `/api` 代理到后端。`LABKIT_WEB_BASE` 与 `LABKIT_EDGE` 可覆盖端到端脚本的目标地址与浏览器路径。

判分入口：

- 后端 45 例黑盒 API/PostgreSQL 验证：`bash verifier/run.sh <mode>`，mode 可取 `baseline|solution|alt|evade-1|evade-2|evade-3|incomplete|web-label|web-self-review`。初始工程应 12 passed / 33 failed；参考解与第二正确实现均 45 passed；不完整实现与三类后端规避在权限、归属、并发、自复核/累计特批目标失败；`web-label`、`web-self-review` 的后端通过但前端判分失败。脚本把当前 `HEAD` 导出到临时目录、应用对应补丁后独立建库并启动服务，不修改工作树。
- 前端 10 例 canonical Vitest 与 17 画面对端到端：同一命令会在独立导出中恢复 `verifier/web/canonical/` 的测试、Vite 配置与 package-lock，再运行 Vitest 和 Edge E2E；也可单独运行 `bash verifier/run-web.sh <mode>`。初始工程应为前端 4 passed / 6 failed、E2E 首个待复核中文标签断言失败；参考解与第二实现均须 10 passed、41 条断言、17 张截图。端到端会验证复核、草稿驳回、发放/签收中间态、三类错误、筛选翻页、库存和效期预警。
- E2E 默认需要 `web/node_modules` 已按 lock 安装；harness 会设置临时 API/Vite 端口并创建独立测试库。也可在手动启动已灌种 API/前端后执行 `cd web && npm run e2e`（默认 8207/5273，Edge 路径可用 `LABKIT_EDGE` 覆盖）。

判分以独立 verifier 的 45 个后端用例、10 个前端用例、17 张带 DOM/状态断言与渲染文本扫描的 E2E 截图证据为准；不依赖交付方 README 或候选人可编辑工作区中的测试自述。
