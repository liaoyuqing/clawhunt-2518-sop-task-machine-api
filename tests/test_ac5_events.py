"""AC5：每次流转都有一条 sop_task_event 记录。"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import SopTaskEvent
from app.sop.enums import TaskStatus
from app.sop.service import SopService
from tests.conftest import EXECUTOR, SUPERVISOR


@pytest.mark.pg
def test_each_transition_writes_exactly_one_event(
    db_session: Session, make_task: Any
) -> None:
    '''连续流转后，事件数等于流转次数，且逐条可追溯。'''

    task = make_task(status=TaskStatus.TODO.value, skippable=True)
    service = SopService(db_session)
    service.start(task.id, actor_id=EXECUTOR)
    assert len(service.list_events(task.id)) == 1
    service.complete(
        task.id,
        actor_id=EXECUTOR,
        output={'note': 'ok'},
        checklist_state={'check-a': True},
    )
    assert len(service.list_events(task.id)) == 2
    service.reopen(task.id, actor_id=SUPERVISOR)
    events = service.list_events(task.id)
    assert len(events) == 3
    assert [e.action for e in events] == ['start', 'complete', 'reopen']


@pytest.mark.pg
def test_event_records_before_and_after_status(
    db_session: Session, make_task: Any
) -> None:
    '''事件记录操作人、前后状态、原因、时间。'''

    task = make_task(status=TaskStatus.TODO.value, skippable=True)
    service = SopService(db_session)
    service.skip(task.id, actor_id=EXECUTOR, reason='流程已确认跳过')
    event = service.list_events(task.id)[0]
    assert event.from_status == TaskStatus.TODO.value
    assert event.to_status == TaskStatus.SKIPPED.value
    assert event.actor_id == EXECUTOR
    assert event.reason == '流程已确认跳过'
    assert event.occurred_at is not None


@pytest.mark.pg
def test_block_and_unblock_events(
    db_session: Session, make_task: Any
) -> None:
    '''blocked → in_progress 的事件链。'''

    task = make_task(status=TaskStatus.TODO.value)
    service = SopService(db_session)
    service.block(
        task.id,
        actor_id=EXECUTOR,
        reason='等待外部资料',
        expected_unblock_date=date(2026, 12, 31),
    )
    service.unblock(task.id, actor_id=EXECUTOR)
    events = service.list_events(task.id)
    assert [(e.from_status, e.to_status) for e in events] == [
        (TaskStatus.TODO.value, TaskStatus.BLOCKED.value),
        (TaskStatus.BLOCKED.value, TaskStatus.IN_PROGRESS.value),
    ]


@pytest.mark.pg
def test_failed_transition_writes_no_event(
    db_session: Session, make_task: Any
) -> None:
    '''失败流转（409/403/422）不写事件。'''

    from app.sop.errors import (
        BusinessRuleError,
        IllegalTransitionError,
        PermissionDeniedError,
    )

    done_task = make_task(status=TaskStatus.DONE.value, skippable=True)
    todo_task = make_task(status=TaskStatus.TODO.value, skippable=True)
    service = SopService(db_session)
    with pytest.raises(IllegalTransitionError):
        service.start(done_task.id, actor_id=EXECUTOR)
    with pytest.raises(PermissionDeniedError):
        service.start(todo_task.id, actor_id='user-outsider-004')
    with pytest.raises(BusinessRuleError):
        service.skip(todo_task.id, actor_id=EXECUTOR, reason='短')
    assert service.list_events(done_task.id) == []
    assert service.list_events(todo_task.id) == []


@pytest.mark.pg
def test_event_rows_persisted_in_db(
    db_session: Session, make_task: Any
) -> None:
    '''事件真的落到 sop_task_event 表。'''

    task = make_task(status=TaskStatus.TODO.value, skippable=True)
    service = SopService(db_session)
    service.start(task.id, actor_id=EXECUTOR)
    db_session.commit()
    count = db_session.scalar(
        select(func.count()).select_from(SopTaskEvent).where(SopTaskEvent.task_id == task.id)
    )
    assert count == 1


@pytest.mark.pg
def test_completion_generates_dependent_todo(
    db_session: Session, make_task: Any, make_dependency: Any
) -> None:
    '''完成后触发依赖步骤的待办生成。'''

    task = make_task(status=TaskStatus.IN_PROGRESS.value)
    make_dependency(task.id)
    service = SopService(db_session)
    service.complete(
        task.id,
        actor_id=EXECUTOR,
        output={},
        checklist_state={'check-a': True},
    )
    from app.db.models import SopTask

    children = list(
        db_session.scalars(select(SopTask).where(SopTask.depends_on_task_id == task.id))
    )
    assert len(children) == 1
    assert children[0].status == TaskStatus.TODO.value


@pytest.mark.pg
def test_skip_also_generates_dependent_todo(
    db_session: Session, make_task: Any, make_dependency: Any
) -> None:
    '''跳过后同样触发依赖步骤的待办生成。'''

    task = make_task(status=TaskStatus.TODO.value, skippable=True)
    make_dependency(task.id)
    service = SopService(db_session)
    service.skip(task.id, actor_id=EXECUTOR, reason='流程已确认跳过')
    from app.db.models import SopTask

    children = list(
        db_session.scalars(select(SopTask).where(SopTask.depends_on_task_id == task.id))
    )
    assert len(children) == 1
    assert children[0].status == TaskStatus.TODO.value