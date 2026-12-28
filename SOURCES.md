# 来源、依赖版本与授权说明

## 1. 代码与内容来源

- 本包的 `api/`、`web/`、`verifier/`、`solution/`、`alt/`、`TASK.md`、`trajectory.md`、`evidence/` 均为本次交付方原创编写；未复制第三方业务代码、题库、客户文档或私有仓库内容。
- 领域规则（双人复核、FEFO、每日限量、效期预警）由通用实验室库存管理实践提炼为合成任务，不来自任何特定实验室的真实制度文本。
- `trajectory.md` 中两轮对话是合成的训练/评测轨迹，角色和反馈不是真实用户记录。

## 2. 合成数据

- 固定随机种子 `SEED=20261227`，由 [`api/seed.py`](api/seed.py) 生成：6 个实验室、20 名用户、40 种普通试剂、12 种危化品、120 个批次、500 条历史流水和 3 张当前演示申请。
- 机构名、人员姓名、用户名、试剂名称、批次号、备注、流水与时间均为合成；不使用真实生产库存、真实姓名、手机号、邮箱、地址、统一社会信用代码或有效外部凭证。
- 日期相对生成当天（UTC）计算，用于覆盖过期、0–7 天紧急、8–30 天关注和更远期批次；不构成任何真实效期信息。
- 测试中的 DSN（如 `postgresql://postgres:clawhunt123@127.0.0.1:5433/...`）仅指向本机隔离开发/评测库，不指向线上服务，也不被任何外部系统接受；评审环境应替换为自己的本地账号。仓库不包含 ClawHunt API key、GitHub token、SSO 密码或生产数据库口令。

## 3. 后端依赖（本机 `.venv` 实测元数据）

| 包 | 锁定版本 | 许可证 | 用途 |
|---|---|---|---|
| FastAPI | 0.115.14 | MIT | HTTP API |
| Uvicorn | 0.34.3 | BSD-3-Clause | ASGI 服务 |
| SQLAlchemy | 2.0.41 | MIT | ORM、事务与行锁 |
| Alembic | 1.16.2 | MIT | 数据库迁移 |
| psycopg / psycopg-binary | 3.2.9 | LGPL-3.0 | PostgreSQL 驱动 |
| Pydantic | 2.11.7 | MIT | 请求校验 |
| pytest | 8.4.1 | MIT | 独立 verifier |
| httpx | 0.28.1 | BSD-3-Clause | 黑盒 HTTP 客户端 |
| Starlette | 0.46.2 | BSD-3-Clause | FastAPI 底层框架（传递依赖） |
| anyio | 4.16.0 | MIT | 异步兼容层（传递依赖） |

锁定清单见 [`api/requirements.txt`](api/requirements.txt)。Python 运行时为 PSF Python 3.12.14（PSF-2.0）；PostgreSQL 17.6 运行时为 PostgreSQL License，仅作为外部服务使用，不随包分发二进制。

## 4. 前端与测试依赖（本机 `node_modules` 实测元数据）

| 包 | 锁定版本 | 许可证 | 用途 |
|---|---|---|---|
| React / React DOM | 18.3.1 | MIT | 界面 |
| Vite | 5.4.14 | MIT | 开发与构建 |
| TypeScript | 5.7.2 | Apache-2.0 | 静态类型 |
| Vitest | 2.1.9 | MIT | 前端测试运行器 |
| jsdom | 25.0.1 | MIT | DOM 测试环境 |
| @testing-library/react | 16.1.0 | MIT | 组件测试 |
| @testing-library/jest-dom | 6.6.3 | MIT | DOM 断言 |
| @vitejs/plugin-react | 4.3.4 | MIT | React 插件 |
| playwright-core | 1.51.1 | Apache-2.0 | 驱动本机 Edge 做端到端验证 |
| @types/react | 18.3.18 | MIT | React 类型 |
| @types/react-dom | 18.3.5 | MIT | React DOM 类型 |
| @types/node | 22.10.2 | MIT | Node 类型 |

完整传递依赖版本见 [`web/package-lock.json`](web/package-lock.json) 与 [`web/pnpm-lock.yaml`](web/pnpm-lock.yaml)。Node 24.22.3 仅是本机实测运行时（MIT 及其第三方声明）；Microsoft Edge 仅是测试时调用的本机浏览器，未随包分发，使用受其自身许可约束；CSS 中引用的中文字体回退到系统字体，不附字体文件。测试截图由本包前端和合成种子生成，不含外部图片素材。

## 5. 授权口径

- 交付方对本包原创代码、文档、测试、截图与合成数据拥有交付权，授权购买方及其模型用于 AI 模型训练、微调、评测、基准构建和改写加工；可修改业务规则、界面和测试以适配后续任务。
- 第三方开源依赖继续遵循上表各自许可证；本包不改变、也不授予超出原许可证的第三方权利。再分发二进制依赖时请附带其原始许可文本。
- `trajectory.md` 中的两轮对话是明确标注的合成轨迹；交付方保证其不包含真实个人信息、商业机密或无权对外交付的内容。
