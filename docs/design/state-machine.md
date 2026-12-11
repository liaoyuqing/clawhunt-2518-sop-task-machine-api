# SOP 待办状态机设计说明（S3-SOP-009）

## 1. 状态与动作

| 状态 | 含义 |
| --- | --- |
| `todo` | 待办，尚未开始 |
| `in_progress` | 执行中 |
| `done` | 已完成 |
| `skipped` | 已跳过 |
| `blocked` | 被阻塞，等待外部条件 |

| 动作 | 端点 | 请求体 |
| --- | --- | --- |
| `start` | `POST /api/sop/tasks/{id}/start` | 无 |
| `complete` | `POST /api/sop/tasks/{id}/complete` | `{output, checklist_state}` |
| `skip` | `POST /api/sop/tasks/{id}/skip` | `{reason}` |
| `block` | `POST /api/sop/tasks/{id}/block` | `{reason, expected_unblock_date}` |
| `unblock` | `POST /api/sop/tasks/{id}/unblock` | 无 |
| `reopen` | `POST /api/sop/tasks/{id}/reopen` | 无（仅主管） |

## 2. 合法流转矩阵

唯一真源：`app/sop/state_machine.py` 的 `LEGAL_TRANSITIONS`。

| 来源状态 | 动作 | 目标状态 |
| --- | --- | --- |
| `todo` | `start` | `in_progress` |
| `todo` | `skip` | `skipped` |
| `todo` | `block` | `blocked` |
| `in_progress` | `complete` | `done` |
| `in_progress` | `skip` | `skipped` |
| `in_progress` | `block` | `blocked` |
| `blocked` | `unblock` | `in_progress` |
| `done` | `reopen` | `todo` |
| `skipped` | `reopen` | `todo` |

5 状态 × 6 动作 = 30 组合，其中合法 9 条、非法 21 条；非法一律 409。
矩阵实测输出见 `docs/checks/ac1-matrix.txt`。

## 3. 判定顺序

请求进入 `SopService` 后按固定顺序判定，保证同一失败原因始终得到同一状态码：

1. **任务存在性** —— 不存在或已软删除 → 404。
2. **操作人角色** —— 不是执行人 / 被委托人 / 主管 → 403。
3. **状态合法性** —— 当前状态不在该动作的合法边 → 409。
4. **动作专属权限** —— `reopen` 仅主管，否则 403。
5. **业务规则** —— 原因缺失 / 少于 5 字、必填检查项未全部勾选、
   `output` 不通过输出表单校验 → 422。

第 3 步先于第 5 步：状态不对时返回 409 而非 422。

## 4. 角色模型

| 角色 | 判定 | 可做什么 |
| --- | --- | --- |
| 执行人 | `task.assignee_id == actor` | 除 `reopen` 外全部动作 |
| 被委托人 | `task.delegate_id == actor` | 除 `reopen` 外全部动作 |
| 主管 | `task.supervisor_id == actor` | 全部动作，含 `reopen` |

`resolve_role` 按「主管 → 执行人 → 被委托人」顺序匹配；都不匹配则 403。

## 5. 业务规则

| 规则 | 常量 / 位置 | 失败状态码 |
| --- | --- | --- |
| 原因不少于 5 个字 | `MIN_REASON_LENGTH`（`app/sop/service.py`） | 422 |
| `skip` 仅限 `skippable` 步骤 | `task.skippable` | 422 |
| 必填检查项全部勾选 | `app/sop/checklist.py` | 422 |
| `output` 通过输出表单校验 | `app/sop/output_validator.py` | 422 |
| `block` 必填 `expected_unblock_date` | `app/sop/service.py` | 422 |

## 6. 事件与审计

每次成功流转在同一个事务里写三样东西：

1. `sop_task` 状态字段更新；
2. `sop_task_event` 新增一条（`action`、`from_status`、`to_status`、`actor_id`、
   `actor_role`、`reason`、`output`、`checklist_state`、`occurred_at`）；
3. `audit_log` 新增一条（`before_state` / `after_state`）。

失败流转（409 / 403 / 422）不写事件、不写审计。

## 7. 依赖步骤待办生成

`sop_task_dependency` 登记前置任务与后继步骤模板。
前置任务 `complete` 或 `skip` 成功后，系统生成后继 `sop_task`（`status=todo`），
并把 `sop_task_dependency.status` 置为 `generated`、回填 `generated_task_id`。
已生成过的不重复生成。

## 8. 对接点

| 依赖工单 | 当前实现 | 切换方式 |
| --- | --- | --- |
| S2-AUDIT | `DbAuditSink` 写 `audit_log` 表 | `SOP_AUDIT_MODE=http` + `SOP_AUDIT_BASE_URL` |
| S3-SOP-010 | `LocalOutputValidator` 按 `output_form.fields` 校验 | `SOP_OUTPUT_VALIDATOR_MODE=http` + `SOP_OUTPUT_VALIDATOR_BASE_URL` |

两个 HTTP 桩保留签名与调用点，未联网实调。

## 9. Redis 缓存

`app/sop/cache.py` 按 `(org_id, site_id, step_code)` 缓存步骤模板定义，TTL 300 秒。
未配置 `SOP_REDIS_URL`、Redis 不可达或缓存内容非法时，一律降级为直连数据库，
不阻断主流程。