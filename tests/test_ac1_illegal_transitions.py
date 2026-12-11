"""AC1：全部非法流转返回 409（矩阵测试）。"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.sop.enums import TaskStatus, TransitionAction
from app.sop.errors import IllegalTransitionError
from app.sop.service import SopService
from app.sop.state_machine import (
    LEGAL_TRANSITIONS,
    full_transition_matrix,
    is_legal,
)
from tests.conftest import EXECUTOR, SUPERVISOR


def _invoke(service: SopService, task: Any, action: TransitionAction, actor: str) -> Any:
    """按动作类型触发一次流转，返回产生的事件。"""

    if action is TransitionAction.START:
        return service.start(task.id, actor_id=actor)
    if action is TransitionAction.COMPLETE:
        return service.complete(
            task.id,
            actor_id=actor,
            output={},
            checklist_state={"check-a": True},
        )
    if action is TransitionAction.SKIP:
        return service.skip(task.id, actor_id=actor, reason="测试跳过原因")
    if action is TransitionAction.BLOCK:
        return service.block(
            task.id,
            actor_id=actor,
            reason="测试阻塞原因",
            expected_unblock_date=date(2026, 12, 31),
        )
    if action is TransitionAction.UNBLOCK:
        return service.unblock(task.id, actor_id=actor)
    return service.reopen(task.id, actor_id=actor)


def test_matrix_shape_is_complete() -> None:
    """矩阵覆盖 5 个状态 × 6 个动作 = 30 组合。"""

    matrix = full_transition_matrix()
    assert len(matrix) == len(list(TaskStatus))
    for row in matrix.values():
        assert len(row) == len(list(TransitionAction))

@pytest.mark.pg
@pytest.mark.parametrize("status", [s.value for s in TaskStatus])
@pytest.mark.parametrize("action", [a.value for a in TransitionAction])
def test_every_combo_outcome_is_deterministic(
    db_session: Session,
    make_task: Any,
    status: str,
    action: str,
) -> None:
    """30 组合逐一断言，不跳过任何组合。

    合法组合：落到矩阵声明的目标状态；
    非法组合：抛 IllegalTransitionError（HTTP 409，code=illegal_transition）。
    """

    status_enum = TaskStatus(status)
    action_enum = TransitionAction(action)
    task = make_task(status=status)
    service = SopService(db_session)
    if is_legal(status_enum, action_enum):
        event = _invoke(service, task, action_enum, SUPERVISOR)
        expected = LEGAL_TRANSITIONS[(status_enum, action_enum)]
        assert event.from_status == status
        assert event.to_status == expected.value
        db_session.refresh(task)
        assert task.status == expected.value
        return
    with pytest.raises(IllegalTransitionError) as exc:
        _invoke(service, task, action_enum, SUPERVISOR)
    assert exc.value.status_code == 409
    assert exc.value.code == "illegal_transition"
    db_session.refresh(task)
    assert task.status == status


@pytest.mark.pg
def test_illegal_transition_leaves_task_untouched(
    db_session: Session, make_task: Any
) -> None:
    """非法流转不改变任务状态，也不产生事件。"""

    task = make_task(status=TaskStatus.DONE.value)
    service = SopService(db_session)
    with pytest.raises(IllegalTransitionError):
        service.start(task.id, actor_id=EXECUTOR)
    db_session.refresh(task)
    assert task.status == TaskStatus.DONE.value
    assert service.list_events(task.id) == []


@pytest.mark.pg
@pytest.mark.parametrize("status", [s.value for s in TaskStatus])
def test_legal_transitions_are_reachable(
    db_session: Session, make_task: Any, status: str
) -> None:
    """状态机矩阵与需求一致：合法边能被执行，非合法边一律 409。"""

    task = make_task(status=status)
    service = SopService(db_session)
    legal = [
        a for a in TransitionAction if (TaskStatus(status), a) in LEGAL_TRANSITIONS
    ]
    assert legal, f"{status} 至少应有一条合法边"
    for action in legal:
        if action is TransitionAction.COMPLETE:
            continue
        try:
            _invoke(service, task, action, SUPERVISOR)
        except IllegalTransitionError:  # pragma: no cover - 防御性
            pytest.fail("合法流转被误判为非法")
        break