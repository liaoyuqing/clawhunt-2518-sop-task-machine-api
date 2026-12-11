"""SOP 待办执行接口。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_actor_id, get_db
from app.api.schemas import (
    BlockRequest,
    CompleteRequest,
    SkipRequest,
    TaskEventOut,
    TaskOut,
    TransitionResponse,
)
from app.sop.service import SopService, build_sop_service

router = APIRouter(prefix="/api/sop/tasks", tags=["sop-tasks"])


def _service(session: Session) -> SopService:
    """按当前配置装配：默认本地校验 + 本地审计。"""

    return build_sop_service(session)


def _response(service: SopService, event: Any, task: Any) -> TransitionResponse:
    generated = [t.id for t in _generated(session=service.session, task_id=task.id)]
    return TransitionResponse(
        task=TaskOut.model_validate(task),
        event=TaskEventOut.model_validate(event),
        generated_task_ids=generated,
    )


def _generated(*, session: Session, task_id: UUID) -> List[Any]:
    from app.db.models import SopTask
    from sqlalchemy import select

    stmt = select(SopTask).where(SopTask.depends_on_task_id == task_id)
    return list(session.scalars(stmt))


@router.get("/{task_id}", response_model=TaskOut, summary="查询任务")
def get_task(
    task_id: UUID,
    session: Session = Depends(get_db),
    actor_id: str = Depends(get_actor_id),
) -> TaskOut:
    service = _service(session)
    task = service.get_task(task_id)
    service.resolve_role(task, actor_id)
    return TaskOut.model_validate(task)


@router.get("/{task_id}/events", response_model=List[TaskEventOut], summary="流转事件列表")
def list_task_events(
    task_id: UUID,
    session: Session = Depends(get_db),
    actor_id: str = Depends(get_actor_id),
) -> List[TaskEventOut]:
    service = _service(session)
    task = service.get_task(task_id)
    service.resolve_role(task, actor_id)
    return [TaskEventOut.model_validate(e) for e in service.list_events(task_id)]


@router.post("/{task_id}/start", response_model=TransitionResponse, summary="开始执行")
def start_task(
    task_id: UUID,
    session: Session = Depends(get_db),
    actor_id: str = Depends(get_actor_id),
) -> TransitionResponse:
    service = _service(session)
    task = service.get_task(task_id)
    event = service.start(task_id, actor_id=actor_id)
    return _response(service, event, task)


@router.post("/{task_id}/complete", response_model=TransitionResponse, summary="完成")
def complete_task(
    task_id: UUID,
    payload: CompleteRequest,
    session: Session = Depends(get_db),
    actor_id: str = Depends(get_actor_id),
) -> TransitionResponse:
    service = _service(session)
    task = service.get_task(task_id)
    event = service.complete(
        task_id,
        actor_id=actor_id,
        output=payload.output,
        checklist_state=payload.checklist_state,
    )
    return _response(service, event, task)


@router.post("/{task_id}/skip", response_model=TransitionResponse, summary="跳过")
def skip_task(
    task_id: UUID,
    payload: SkipRequest,
    session: Session = Depends(get_db),
    actor_id: str = Depends(get_actor_id),
) -> TransitionResponse:
    service = _service(session)
    task = service.get_task(task_id)
    event = service.skip(task_id, actor_id=actor_id, reason=payload.reason)
    return _response(service, event, task)


@router.post("/{task_id}/block", response_model=TransitionResponse, summary="阻塞")
def block_task(
    task_id: UUID,
    payload: BlockRequest,
    session: Session = Depends(get_db),
    actor_id: str = Depends(get_actor_id),
) -> TransitionResponse:
    service = _service(session)
    task = service.get_task(task_id)
    event = service.block(
        task_id,
        actor_id=actor_id,
        reason=payload.reason,
        expected_unblock_date=payload.expected_unblock_date,
    )
    return _response(service, event, task)


@router.post("/{task_id}/unblock", response_model=TransitionResponse, summary="解除阻塞")
def unblock_task(
    task_id: UUID,
    session: Session = Depends(get_db),
    actor_id: str = Depends(get_actor_id),
) -> TransitionResponse:
    service = _service(session)
    task = service.get_task(task_id)
    event = service.unblock(task_id, actor_id=actor_id)
    return _response(service, event, task)


@router.post("/{task_id}/reopen", response_model=TransitionResponse, summary="重新打开（仅主管）")
def reopen_task(
    task_id: UUID,
    session: Session = Depends(get_db),
    actor_id: str = Depends(get_actor_id),
) -> TransitionResponse:
    service = _service(session)
    task = service.get_task(task_id)
    event = service.reopen(task_id, actor_id=actor_id)
    return _response(service, event, task)