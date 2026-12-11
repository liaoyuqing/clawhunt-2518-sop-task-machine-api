"""请求 / 响应模型。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class CompleteRequest(BaseModel):
    """complete 请求体。"""

    output: Optional[Dict[str, Any]] = Field(
        default=None, description="步骤输出，须通过步骤输出表单校验（S3-SOP-010）"
    )
    checklist_state: Optional[Dict[str, Any]] = Field(
        default=None, description="检查项勾选状态，键为检查项名称"
    )


class SkipRequest(BaseModel):
    """skip 请求体。"""

    reason: Optional[str] = Field(default=None, description="跳过原因，不少于 5 个字")


class BlockRequest(BaseModel):
    """block 请求体。"""

    reason: Optional[str] = Field(default=None, description="阻塞原因，不少于 5 个字")
    expected_unblock_date: Optional[date] = Field(default=None, description="预计解除阻塞日期")


class TaskEventOut(BaseModel):
    """流转事件。"""

    id: UUID
    task_id: UUID
    action: str
    from_status: str
    to_status: str
    actor_id: str
    actor_role: str
    reason: Optional[str] = None
    occurred_at: datetime

    model_config = {"from_attributes": True}


class TaskOut(BaseModel):
    """任务快照。"""

    id: UUID
    org_id: UUID
    site_id: UUID
    step_code: str
    title: str
    status: str
    assignee_id: str
    delegate_id: Optional[str] = None
    supervisor_id: Optional[str] = None
    skippable: bool
    output: Optional[Dict[str, Any]] = None
    checklist_state: Optional[Dict[str, Any]] = None
    blocked_reason: Optional[str] = None
    expected_unblock_date: Optional[date] = None
    skipped_reason: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class TransitionResponse(BaseModel):
    """流转响应：任务新状态 + 本次产生的事件。"""

    task: TaskOut
    event: TaskEventOut
    generated_task_ids: List[UUID] = Field(default_factory=list)


class ErrorOut(BaseModel):
    """统一错误响应。"""

    code: str
    message: str
    detail: Dict[str, Any] = Field(default_factory=dict)