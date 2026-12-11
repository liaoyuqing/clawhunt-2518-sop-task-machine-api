"""SOP 待办执行服务：状态流转、事件记录、审计与依赖待办生成。"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import DbAuditSink
from app.db.models import SopTask, SopTaskDependency, SopTaskEvent
from app.sop.checklist import assert_checklist_complete
from app.sop.enums import ActorRole, TaskStatus, TransitionAction
from app.sop.errors import (
    BusinessRuleError,
    IllegalTransitionError,
    PermissionDeniedError,
    TaskNotFoundError,
)
from app.sop.output_validator import LocalOutputValidator
from app.sop.state_machine import LEGAL_TRANSITIONS, target_of

MIN_REASON_LENGTH = 5


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SopService:
    """所有流转的唯一入口：先判状态合法性，再判权限与业务规则，最后落库。"""

    def __init__(
        self,
        session: Session,
        *,
        output_validator: Optional[Any] = None,
        audit_sink: Optional[Any] = None,
    ) -> None:
        self._session = session
        self.session = session
        self._output_validator = output_validator or LocalOutputValidator()
        self._audit = audit_sink or DbAuditSink(session)

    # ---------- 查询 ----------

    def get_task(self, task_id: UUID, *, org_id: Optional[UUID] = None) -> SopTask:
        task = self._session.get(SopTask, task_id)
        if task is None or task.deleted_at is not None:
            raise TaskNotFoundError(f"任务 {task_id} 不存在", detail={"task_id": str(task_id)})
        if org_id is not None and task.org_id != org_id:
            raise TaskNotFoundError(f"任务 {task_id} 不存在", detail={"task_id": str(task_id)})
        return task

    def list_events(self, task_id: UUID) -> List[SopTaskEvent]:
        stmt = (
            select(SopTaskEvent)
            .where(SopTaskEvent.task_id == task_id)
            .order_by(SopTaskEvent.occurred_at.asc(), SopTaskEvent.created_at.asc())
        )
        return list(self._session.scalars(stmt))

    # ---------- 权限 ----------

    def resolve_role(self, task: SopTask, actor_id: str) -> ActorRole:
        """判定操作人角色；不是执行人 / 被委托人 / 主管时抛 403。"""

        if task.supervisor_id and actor_id == task.supervisor_id:
            return ActorRole.SUPERVISOR
        if task.assignee_id == actor_id:
            return ActorRole.EXECUTOR
        if task.delegate_id and actor_id == task.delegate_id:
            return ActorRole.DELEGATE
        raise PermissionDeniedError(
            "仅执行人、被委托人或主管可对该任务执行操作",
            detail={"actor_id": actor_id},
        )
    # ---------- 校验 ----------

    @staticmethod
    def _assert_reason(reason: Optional[str], *, field: str = "reason") -> str:
        """原因必须存在且不少于 5 个字（AC2）。"""

        text = (reason or "").strip()
        if not text:
            raise BusinessRuleError(
                f"{field} 为必填项",
                detail={"field": field, "issue": "missing", "min_length": MIN_REASON_LENGTH},
            )
        if len(text) < MIN_REASON_LENGTH:
            raise BusinessRuleError(
                f"{field} 不少于 {MIN_REASON_LENGTH} 个字",
                detail={
                    "field": field,
                    "issue": "too_short",
                    "min_length": MIN_REASON_LENGTH,
                    "actual_length": len(text),
                },
            )
        return text

    @staticmethod
    def _assert_skippable(task: SopTask) -> None:
        """skip 仅限 skippable 步骤。"""

        if not task.skippable:
            raise BusinessRuleError(
                "该步骤不可跳过（skippable=false）",
                detail={"task_id": str(task.id), "skippable": False},
            )

    @staticmethod
    def _assert_supervisor(role: ActorRole, action: TransitionAction) -> None:
        """reopen 仅限主管（AC3）。"""

        if action is TransitionAction.REOPEN and role is not ActorRole.SUPERVISOR:
            raise PermissionDeniedError(
                "仅主管可执行 reopen 操作",
                detail={"required_role": ActorRole.SUPERVISOR.value},
            )

    # ---------- 流转 ----------

    def _transition(
        self,
        task: SopTask,
        *,
        action: TransitionAction,
        actor_id: str,
        role: ActorRole,
        reason: Optional[str] = None,
        output: Optional[Dict[str, Any]] = None,
        checklist_state: Optional[Dict[str, Any]] = None,
        expected_unblock_date: Optional[date] = None,
    ) -> SopTaskEvent:
        """执行一次流转并写入事件 + 审计日志（AC5）。"""

        from_status = TaskStatus(task.status)
        # 1) 状态合法性（AC1）：非法流转一律 409
        to_status = target_of(from_status, action)
        # 2) 权限（AC3）
        self._assert_supervisor(role, action)
        before = {
            "status": task.status,
            "output": task.output,
            "checklist_state": task.checklist_state,
            "blocked_reason": task.blocked_reason,
            "expected_unblock_date": (
                task.expected_unblock_date.isoformat()
                if task.expected_unblock_date
                else None
            ),
            "skipped_reason": task.skipped_reason,
        }
        # 3) 落库状态变更
        task.status = to_status.value
        if action is TransitionAction.START:
            task.started_at = task.started_at or _utcnow()
        elif action is TransitionAction.COMPLETE:
            task.output = output
            task.checklist_state = checklist_state
            task.completed_at = _utcnow()
        elif action is TransitionAction.SKIP:
            task.skipped_reason = reason
        elif action is TransitionAction.BLOCK:
            task.blocked_reason = reason
            task.expected_unblock_date = expected_unblock_date
        elif action is TransitionAction.UNBLOCK:
            task.blocked_reason = None
            task.expected_unblock_date = None
        elif action is TransitionAction.REOPEN:
            task.completed_at = None
            task.skipped_reason = None
            task.started_at = None
        task.updated_at = _utcnow()
        # 4) 事件（AC5）：每次流转恰好一条
        event = SopTaskEvent(
            org_id=task.org_id,
            site_id=task.site_id,
            task_id=task.id,
            action=action.value,
            from_status=from_status.value,
            to_status=to_status.value,
            actor_id=actor_id,
            actor_role=role.value,
            reason=reason,
            output=output,
            checklist_state=checklist_state,
            occurred_at=_utcnow(),
            created_by=actor_id,
        )
        self._session.add(event)
        # 5) 审计日志（S2-AUDIT 对接点）
        self._audit.record(
            org_id=task.org_id,
            site_id=task.site_id,
            action=f"sop.task.{action.value}",
            actor_id=actor_id,
            subject_type="sop_task",
            subject_id=str(task.id),
            before_state=before,
            after_state={
                "status": task.status,
                "output": task.output,
                "checklist_state": task.checklist_state,
                "blocked_reason": task.blocked_reason,
                "expected_unblock_date": (
                    task.expected_unblock_date.isoformat()
                    if task.expected_unblock_date
                    else None
                ),
                "skipped_reason": task.skipped_reason,
            },
        )
        self._session.flush()
        # 6) 完成或跳过后生成依赖步骤待办
        if action in (TransitionAction.COMPLETE, TransitionAction.SKIP):
            self._materialize_dependents(task)
        self._session.flush()
        return event
    def _materialize_dependents(self, task: SopTask) -> List[SopTask]:
        """完成或跳过后，把依赖该步骤的后继待办置为 todo。"""

        stmt = select(SopTaskDependency).where(
            SopTaskDependency.prerequisite_task_id == task.id,
            SopTaskDependency.status == "waiting",
        )
        created: List[SopTask] = []
        for dep in self._session.scalars(stmt):
            if dep.generated_task_id is not None:
                continue
            child = SopTask(
                org_id=task.org_id,
                site_id=task.site_id,
                step_code=dep.dependent_step_code,
                title=dep.dependent_title,
                description=dep.dependent_description,
                status=TaskStatus.TODO.value,
                assignee_id=dep.dependent_assignee_id,
                delegate_id=dep.dependent_delegate_id,
                supervisor_id=dep.dependent_supervisor_id,
                skippable=dep.dependent_skippable,
                required_checklist=list(dep.dependent_required_checklist or []),
                output_form=dict(dep.dependent_output_form or {}),
                depends_on_task_id=task.id,
                created_by=task.created_by,
            )
            self._session.add(child)
            self._session.flush()
            dep.generated_task_id = child.id
            dep.status = "generated"
            created.append(child)
        return created

    # ---------- 各动作 ----------

    def start(self, task_id: UUID, *, actor_id: str) -> SopTaskEvent:
        task = self.get_task(task_id)
        role = self.resolve_role(task, actor_id)
        return self._transition(task, action=TransitionAction.START, actor_id=actor_id, role=role)

    def complete(
        self,
        task_id: UUID,
        *,
        actor_id: str,
        output: Optional[Dict[str, Any]],
        checklist_state: Optional[Dict[str, Any]],
    ) -> SopTaskEvent:
        """complete 要求必填检查项全勾选（AC4）且 output 通过输出表单校验。"""

        task = self.get_task(task_id)
        role = self.resolve_role(task, actor_id)
        # 状态合法性先判：非法流转是 409 而不是 422
        from_status = TaskStatus(task.status)
        if (from_status, TransitionAction.COMPLETE) not in LEGAL_TRANSITIONS:
            raise IllegalTransitionError(
                f"当前状态 {from_status.value} 不允许动作 complete",
                detail={"from_status": from_status.value, "action": "complete"},
            )
        assert_checklist_complete(task.required_checklist or [], checklist_state)
        self._output_validator.validate(task.output_form or {}, output)
        return self._transition(
            task,
            action=TransitionAction.COMPLETE,
            actor_id=actor_id,
            role=role,
            output=output,
            checklist_state=checklist_state,
        )

    def skip(self, task_id: UUID, *, actor_id: str, reason: Optional[str]) -> SopTaskEvent:
        task = self.get_task(task_id)
        role = self.resolve_role(task, actor_id)
        from_status = TaskStatus(task.status)
        if (from_status, TransitionAction.SKIP) not in LEGAL_TRANSITIONS:
            raise IllegalTransitionError(
                f"当前状态 {from_status.value} 不允许动作 skip",
                detail={"from_status": from_status.value, "action": "skip"},
        )
        self._assert_skippable(task)
        text = self._assert_reason(reason)
        return self._transition(
            task,
            action=TransitionAction.SKIP,
            actor_id=actor_id,
            role=role,
            reason=text,
        )

    def block(
        self,
        task_id: UUID,
        *,
        actor_id: str,
        reason: Optional[str],
        expected_unblock_date: Optional[date],
    ) -> SopTaskEvent:
        task = self.get_task(task_id)
        role = self.resolve_role(task, actor_id)
        from_status = TaskStatus(task.status)
        if (from_status, TransitionAction.BLOCK) not in LEGAL_TRANSITIONS:
            raise IllegalTransitionError(
                f"当前状态 {from_status.value} 不允许动作 block",
                detail={"from_status": from_status.value, "action": "block"},
        )
        text = self._assert_reason(reason)
        if expected_unblock_date is None:
            raise BusinessRuleError(
                "expected_unblock_date 为必填项",
                detail={"field": "expected_unblock_date", "issue": "missing"},
            )
        return self._transition(
            task,
            action=TransitionAction.BLOCK,
            actor_id=actor_id,
            role=role,
            reason=text,
            expected_unblock_date=expected_unblock_date,
        )

    def unblock(self, task_id: UUID, *, actor_id: str) -> SopTaskEvent:
        task = self.get_task(task_id)
        role = self.resolve_role(task, actor_id)
        return self._transition(task, action=TransitionAction.UNBLOCK, actor_id=actor_id, role=role)

    def reopen(self, task_id: UUID, *, actor_id: str) -> SopTaskEvent:
        task = self.get_task(task_id)
        role = self.resolve_role(task, actor_id)
        from_status = TaskStatus(task.status)
        if (from_status, TransitionAction.REOPEN) not in LEGAL_TRANSITIONS:
            raise IllegalTransitionError(
                f"当前状态 {from_status.value} 不允许动作 reopen",
                detail={"from_status": from_status.value, "action": "reopen"},
        )
        self._assert_supervisor(role, TransitionAction.REOPEN)
        return self._transition(task, action=TransitionAction.REOPEN, actor_id=actor_id, role=role)


def build_sop_service(session: Session) -> SopService:
    """按环境变量装配服务：默认本地校验 + 本地审计；显式配置才启用 HTTP 转发。"""

    from app.audit.service import HttpAuditSink
    from app.config import load_settings
    from app.sop.output_validator import HttpOutputValidator

    settings = load_settings(require_database=False)
    validator: Any = LocalOutputValidator()
    if settings.output_validator_mode == "http":
        if not settings.output_validator_base_url:
            raise RuntimeError(
                "SOP_OUTPUT_VALIDATOR_MODE=http 时必须提供 SOP_OUTPUT_VALIDATOR_BASE_URL"
            )
        validator = HttpOutputValidator(
            settings.output_validator_base_url,
            settings.validator_timeout_seconds,
            allow_insecure=settings.allow_insecure_http,
        )
    audit_sink: Any = DbAuditSink(session)
    if settings.audit_mode == "http":
        if not settings.audit_base_url:
            raise RuntimeError("SOP_AUDIT_MODE=http 时必须提供 SOP_AUDIT_BASE_URL")
        audit_sink = HttpAuditSink(
            settings.audit_base_url,
            settings.audit_timeout_seconds,
            allow_insecure=settings.allow_insecure_http,
        )
    return SopService(session, output_validator=validator, audit_sink=audit_sink)
