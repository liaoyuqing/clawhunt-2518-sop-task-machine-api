"""SOP 业务表模型：sop_task / sop_task_event / sop_task_dependency / sop_step_template。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import AuditColumnsMixin, Base, UUIDPrimaryKeyMixin


class SopTask(UUIDPrimaryKeyMixin, AuditColumnsMixin, Base):
    """SOP 待办任务（一条工作单）。"""

    __tablename__ = "sop_task"

    org_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    site_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    step_code: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="todo", index=True)
    assignee_id: Mapped[str] = mapped_column(String(64), nullable=False)
    delegate_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    supervisor_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    skippable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    required_checklist: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    output_form: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    output: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    checklist_state: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    blocked_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    expected_unblock_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    skipped_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    depends_on_task_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("sop_task.id"), nullable=True
    )

    events: Mapped[List["SopTaskEvent"]] = relationship(
        back_populates="task", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_sop_task_org_status", "org_id", "status"),
    )


class SopTaskEvent(UUIDPrimaryKeyMixin, AuditColumnsMixin, Base):
    """每次流转一条不可变事件记录（AC5）。"""

    __tablename__ = "sop_task_event"

    org_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    site_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    task_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("sop_task.id"), nullable=False, index=True
    )
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    from_status: Mapped[str] = mapped_column(String(32), nullable=False)
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    output: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    checklist_state: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    task: Mapped[SopTask] = relationship(back_populates="events")

    __table_args__ = (
        Index("ix_sop_task_event_task_occurred", "task_id", "occurred_at"),
    )


class SopTaskDependency(UUIDPrimaryKeyMixin, AuditColumnsMixin, Base):
    """依赖步骤：前置任务完成或跳过后，生成后继待办。"""

    __tablename__ = "sop_task_dependency"

    org_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    site_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    prerequisite_task_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("sop_task.id"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="waiting")
    dependent_step_code: Mapped[str] = mapped_column(String(64), nullable=False)
    dependent_title: Mapped[str] = mapped_column(String(255), nullable=False)
    dependent_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    dependent_assignee_id: Mapped[str] = mapped_column(String(64), nullable=False)
    dependent_delegate_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    dependent_supervisor_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    dependent_skippable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    dependent_required_checklist: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    dependent_output_form: Mapped[Dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    generated_task_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("sop_task.id"), nullable=True
    )


class SopStepTemplate(UUIDPrimaryKeyMixin, AuditColumnsMixin, Base):
    """步骤模板：定义 skippable / 必填检查项 / 输出表单（可缓存于 Redis）。"""

    __tablename__ = "sop_step_template"

    org_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    site_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    step_code: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    skippable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    required_checklist: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    output_form: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    __table_args__ = (
        UniqueConstraint("org_id", "site_id", "step_code", "version", name="uq_sop_step_template"),
    )


class AuditLog(UUIDPrimaryKeyMixin, AuditColumnsMixin, Base):
    """审计日志落地表（S2-AUDIT 未就绪时的本地落库实现）。"""

    __tablename__ = "audit_log"

    org_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    site_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    subject_type: Mapped[str] = mapped_column(String(64), nullable=False)
    subject_id: Mapped[str] = mapped_column(String(64), nullable=False)
    before_state: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    after_state: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class SopIdentityNonce(UUIDPrimaryKeyMixin, AuditColumnsMixin, Base):
    """身份断言 nonce：唯一索引保证同一 nonce 只能成功消费一次（防重放）。"""

    __tablename__ = "sop_identity_nonces"

    nonce: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
