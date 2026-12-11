# 会员空间平台 · SOP 待办状态机与执行接口（S3-SOP-009）

后端 API 实现：SOP 待办任务的状态机、执行接口、流转事件记录与审计日志。
技术栈：Python 3.11+ / FastAPI / SQLAlchemy 2 / Alembic / PostgreSQL 16（pgvector）/ Redis。

## 1. 交付范围

| 交付物 | 位置 |
| --- | --- |
| 状态机代码 | `app/sop/state_machine.py` |
| 执行接口 | `app/sop/service.py` + `app/api/routes.py` |
| `sop_task_event` 迁移 | `migrations/versions/0001_sop_task_state_machine.py` |
| 测试 | `tests/`（pytest，真实 PostgreSQL 16） |
| 实测日志 | `docs/checks/` |

## 2. 依赖与安装

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt      # Windows
pip install -r requirements-dev.txt                # 含 pytest-cov
```

`requirements.txt` 固定版本：`fastapi==0.115.6`、`uvicorn==0.34.0`、`SQLAlchemy==2.0.36`、
`alembic==1.14.0`、`psycopg[binary]==3.2.3`、`pydantic==2.10.4`、`redis==5.2.1`、
`httpx==0.27.2`、`pytest==8.4.2`。无任何向境外发送数据的第三方 SDK。

## 3. 配置（只从环境变量读取）

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| `SOP_DATABASE_URL` | 是 | SQLAlchemy 连接串，`postgresql+psycopg://<user>:<password>@<host>:5432/<db>` |
| `SOP_TEST_DSN` | 测试用 | 与 `SOP_DATABASE_URL` 同格式；不设置则 PG 相关用例跳过 |
| `SOP_REDIS_URL` | 否 | Redis 连接串，需要认证时把口令写在 userinfo 段；不设置或不可达则缓存降级为直连数据库 |
| `SOP_AUDIT_MODE` | 否 | `db`（默认，本地 `audit_log` 表落库）/ `http`（S2-AUDIT 对接桩） |
| `SOP_AUDIT_BASE_URL` | 否 | `http` 模式下的审计服务地址 |
| `SOP_OUTPUT_VALIDATOR_MODE` | 否 | `local`（默认，本地表单校验）/ `http`（S3-SOP-010 对接桩） |
| `SOP_OUTPUT_VALIDATOR_BASE_URL` | 否 | `http` 模式下的输出表单服务地址 |
| `SOP_IDENTITY_HMAC_SECRET` | 生产必填 | 身份断言 HMAC 密钥；未配置时写接口一律 503 `identity_secret_missing`（fail closed） |
| `SOP_AUDIT_TIMEOUT_SECONDS` | 否 | 审计 HTTP 桩超时，默认 3.0 秒 |
| `SOP_VALIDATOR_TIMEOUT_SECONDS` | 否 | 输出表单 HTTP 桩超时，默认 3.0 秒 |
| `SOP_ALLOW_INSECURE_HTTP` | 否 | 默认 `false`：外部服务地址必须是 https，置 `true` 才允许 http（仅内网联调） |

参考 `docs/design/state-machine.md` 的「对接点」一节了解外部依赖边界。

## 4. 数据库迁移

```bash
export SOP_DATABASE_URL='postgresql+psycopg://<user>:<password>@<host>:5432/<db>'
python -m alembic upgrade head
python -m alembic downgrade base
```

迁移会创建 pgvector 扩展与 6 张表：`sop_task`、`sop_task_event`、`sop_task_dependency`、
`sop_step_template`、`audit_log`、`sop_identity_nonces`。两个 revision 依次执行：
`0001_sop_task_state_machine` → `0002_sop_identity_nonces`。`migrations/env.py` 从
`SOP_DATABASE_URL` 读取连接串，`alembic.ini` 内不写连接串。

预期输出：

```
INFO  [alembic.runtime.migration] Running upgrade  -> 0001_sop_task_state_machine, SOP 待办状态机与事件表
INFO  [alembic.runtime.migration] Running upgrade 0001_sop_task_state_machine -> 0002_sop_identity_nonces, 身份断言 nonce 防重放
```

## 5. 启动服务

```bash
export SOP_DATABASE_URL='postgresql+psycopg://<user>:<password>@<host>:5432/<db>'
python -m uvicorn app.api.app:app --port 8000
```

预期输出（启动后进程持续监听 8000 端口，监听地址由部署环境决定，本文不打印地址）：

```
INFO:     Started server process [12345]
INFO:     Application startup complete.
```

## 6. 运行测试

测试跑在真实 PostgreSQL 16 上（不提供 SQLite 替身）。

```bash
export SOP_DATABASE_URL='postgresql+psycopg://<user>:<password>@<host>:5432/<db>'
export SOP_TEST_DSN=$SOP_DATABASE_URL
export SOP_REDIS_URL='redis://redis.internal:6379/0'   # 需要认证时在主机前加 userinfo 段
python -m pytest tests -o addopts= -p no:cacheprovider -q
```

预期输出：

```
186 passed, 2 skipped in 231.75s (0:03:51)
```

2 个 skip 都来自 `tests/test_cache.py`：未设置 `SOP_REDIS_URL` 时 Redis 缓存用例跳过（缓存降级为直连数据库），
其余 186 条全部通过，其中包含需要真实 PostgreSQL 16 的用例。

不连数据库、不设置任何环境变量也能跑的离线套件（只验证状态机矩阵本身）：

```bash
python -m pytest tests/test_state_machine_offline.py -q
```

预期输出：

```
65 passed in 0.08s
```

一键产出全部证据日志（迁移往返 + 分套件测试 + 汇总）：

```bash
python scripts/run_checks.py --pg
```

预期输出：

```
migration-downgrade: exit=0
migration-upgrade: exit=0
ac1: exit=0
ac2: exit=0
ac3: exit=0
ac4: exit=0
ac5: exit=0
suite-api: exit=0
suite-cache: exit=0
ac4-isolation: exit=0
12-identity-assertion: exit=0
14-http-stub: exit=0
13-offline-state-machine: exit=0
15-all-suite: exit=0
RESULT: PASS
```

其它证据脚本：

```bash
python scripts/report_matrix.py     # -> docs/checks/ac1-matrix.txt
python scripts/report_evidence.py   # -> docs/checks/ac-rules.txt
python scripts/pg_migration_check.py # -> docs/checks/migration-pg.txt
```

## 7. 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/sop/tasks/{id}/start` | todo → in_progress |
| `POST` | `/api/sop/tasks/{id}/complete` | in_progress → done；body `{output, checklist_state}` |
| `POST` | `/api/sop/tasks/{id}/skip` | todo/in_progress → skipped；body `{reason}` |
| `POST` | `/api/sop/tasks/{id}/block` | todo/in_progress → blocked；body `{reason, expected_unblock_date}` |
| `POST` | `/api/sop/tasks/{id}/unblock` | blocked → in_progress |
| `POST` | `/api/sop/tasks/{id}/reopen` | done/skipped → todo；仅主管 |
| `GET` | `/api/sop/tasks/{id}` | 查询任务 |
| `GET` | `/api/sop/tasks/{id}/events` | 流转事件列表 |

### 7.1 身份断言（HMAC 签名，禁止裸 X-Actor-Id 冒名）

写接口要求四个请求头，缺一不可：

| 请求头 | 说明 |
| --- | --- |
| `X-Actor-Id` | 操作人标识 |
| `X-Timestamp` | Unix 秒级时间戳，允许 ±300 秒偏差 |
| `X-Nonce` | 随机串（≤128 字符），落库唯一索引，防重放 |
| `X-Signature` | `HMAC-SHA256(secret, canonical)` 小写 hex |

canonical 串为 `METHOD\nPATH\nACTOR_ID\nTIMESTAMP\nNONCE`（`\n` 连接，PATH 为不含查询串的路径）。
签名绑定方法与路径，把 start 的签名用到 skip 上会失败。

校验顺序与失败语义：

1. `SOP_IDENTITY_HMAC_SECRET` 未配置 → **503 `identity_secret_missing`**（fail closed，绝不降级为信任裸头）；
2. 四个头缺失 → **401 `identity_assertion_missing`**（响应 detail 列出缺哪些头）；
3. 时间戳偏差超过 ±300 秒 → **401 `timestamp_expired`**；
4. 签名不匹配 → **401 `signature_invalid`**；
5. nonce 已用过（唯一索引冲突）→ **401 `nonce_replayed`**。

签名通过后仍按业务权限判定：操作人不是执行人/被委托人/主管，或非主管执行 reopen → **403 `forbidden`**。
401 表示「你不是你声称的人」，403 表示「你是，但没这个权限」，两者不混用。

错误响应体：`{"code": "...", "message": "...", "detail": {...}}`。

| 状态码 | code | 触发条件 |
| --- | --- | --- |
| 409 | `illegal_transition` | 当前状态不允许该动作 |
| 422 | `business_rule_violation` | 原因缺失 / 少于 5 字、必填检查项未勾选、output 不合表单 |
| 403 | `forbidden` | 操作人不是执行人 / 被委托人 / 主管，或非主管执行 reopen |
| 404 | `task_not_found` | 任务不存在或已软删除 |
| 401 | `identity_assertion_missing` / `timestamp_expired` / `signature_invalid` / `nonce_replayed` | 身份断言缺失或校验失败（见 7.1） |
| 503 | `identity_secret_missing` | `SOP_IDENTITY_HMAC_SECRET` 未配置（fail closed） |
| 502/503 | `remote_service_failed` / `remote_service_unavailable` | 审计或输出表单外部服务返回错误 / 不可达 |

## 8. 状态机

```
todo ──start──▶ in_progress ──complete──▶ done
  │                  │
  ├──skip──▶ skipped │──skip──▶ skipped
  ├──block──▶ blocked ◀──block──┘
  │                │
  │                └──unblock──▶ in_progress
  └──reopen(主管)──▶ todo ◀──reopen(主管)── done / skipped
```

合法流转 9 条，非法组合 21 条，全部返回 409。矩阵见 `docs/checks/ac1-matrix.txt`。

## 9. 外部依赖与 mock 边界

| 依赖工单 | 本单做法 | 替换点 |
| --- | --- | --- |
| S2-AUDIT（审计日志） | 本地 `audit_log` 表落库（`app/audit/service.py` `DbAuditSink`） | 置 `SOP_AUDIT_MODE=http` 后由 `HttpAuditSink` 转发到 `POST {base_url}/api/v1/audit/events` |
| S3-SOP-010（步骤输出表单校验） | 本地表单校验器（`app/sop/output_validator.py` `LocalOutputValidator`） | 置 `SOP_OUTPUT_VALIDATOR_MODE=http` 后由 `HttpOutputValidator` 转发到 `POST {base_url}/api/v1/sop/output-forms/validate` |
| Redis | 步骤模板缓存（`app/sop/cache.py`），未配置或不可用时自动降级为直连数据库 | `SOP_REDIS_URL` |

两个 HTTP 桩是**真转发实现**（标准库 `urllib.request`，无第三方 SDK）：

- 地址只允许 https（`SOP_ALLOW_INSECURE_HTTP=true` 才放行 http 内网联调地址）；
- 超时可配（`SOP_AUDIT_TIMEOUT_SECONDS` / `SOP_VALIDATOR_TIMEOUT_SECONDS`，默认 3.0 秒）；
- 失败语义：连接不上/超时 → 503 `remote_service_unavailable`，对方 5xx 或响应不是合法 JSON → 502 `remote_service_failed`；
- 事务回滚：审计或输出校验失败时本次流转整体回滚，任务状态与事件数保持不变（见 `tests/test_http_stubs.py`）。

测试用 `monkeypatch` 替换 `urllib.request.urlopen`，因此跑测试**零外发**，同时断言了目标 URL、超时值与回滚行为；
默认（未开 http 模式）下一次 `urlopen` 都不应发生，用例以「一调用就抛异常」的假 urlopen 证明这一点。

## 10. 数据表

全部业务表含统一列：`id`(UUID)、`org_id`、`site_id`、`created_at`、`created_by`、
`updated_at`、`deleted_at`（软删除）。金额类字段不在本单范围。

| 表 | 说明 |
| --- | --- |
| `sop_task` | 待办任务，状态字段 `status` |
| `sop_task_event` | 每次流转一条：操作人、前后状态、原因、时间 |
| `sop_task_dependency` | 依赖步骤登记，前置完成/跳过后生成后继待办 |
| `sop_step_template` | 步骤模板定义（skippable / 必填检查项 / 输出表单） |
| `audit_log` | 审计日志落库 |
| `sop_identity_nonces` | 已用 nonce（`nonce` 唯一索引），用于防重放 |

## 11. 数据与保密

测试数据全部虚构（`user-executor-001` / `user-delegate-002` / `user-supervisor-003` 等），
不含任何真实个人信息或企业信息；仓库与文档中不含客户名称、口令或内网地址。

## 12. 目录结构

```
app/
  api/        FastAPI 路由、请求响应模型、依赖（含身份断言）
  audit/      审计日志（本地落库 + HTTP 桩）
  identity.py HMAC 签名与校验（canonical 串、时间窗、nonce）
  db/         声明式模型、会话工厂
  sop/        状态机、执行服务、事件、缓存、输出校验
migrations/  Alembic 迁移
scripts/     证据与校验脚本
tests/       pytest 用例（AC1-AC5 + 接口 + 缓存 + PG 专项 + 离线状态机 + 身份断言 + HTTP 桩）
docs/checks/ 实测日志与矩阵证据
```