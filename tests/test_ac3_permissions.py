"""AC3：非执行人操作返回 403，被委托人可操作。"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.sop.enums import ActorRole, TaskStatus, TransitionAction
from app.sop.errors import PermissionDeniedError
from app.sop.service import SopService
from tests.conftest import DELEGATE, EXECUTOR, OUTSIDER, SUPERVISOR


@pytest.mark.pg
@pytest.mark.parametrize('actor', [OUTSIDER, 'user-unknown-999'])
def test_non_executor_gets_403(
    db_session: Session, make_task: Any, actor: str
) -> None:
    '''非执行人 / 被委托人 / 主管 → 403。'''

    task = make_task(status=TaskStatus.TODO.value)
    service = SopService(db_session)
    with pytest.raises(PermissionDeniedError) as exc:
        service.start(task.id, actor_id=actor)
    assert exc.value.status_code == 403
    assert exc.value.code == 'forbidden'


@pytest.mark.pg
def test_executor_can_start(
    db_session: Session, make_task: Any
) -> None:
    '''执行人可操作。'''

    task = make_task(status=TaskStatus.TODO.value)
    service = SopService(db_session)
    event = service.start(task.id, actor_id=EXECUTOR)
    assert event.to_status == TaskStatus.IN_PROGRESS.value
    assert event.actor_role == ActorRole.EXECUTOR.value


@pytest.mark.pg
def test_delegate_can_start(
    db_session: Session, make_task: Any
) -> None:
    '''被委托人可操作。'''

    task = make_task(status=TaskStatus.TODO.value, delegate_id=DELEGATE)
    service = SopService(db_session)
    event = service.start(task.id, actor_id=DELEGATE)
    assert event.to_status == TaskStatus.IN_PROGRESS.value
    assert event.actor_role == ActorRole.DELEGATE.value


@pytest.mark.pg
def test_supervisor_can_start(
    db_session: Session, make_task: Any
) -> None:
    '''主管可操作。'''

    task = make_task(status=TaskStatus.TODO.value, supervisor_id=SUPERVISOR)
    service = SopService(db_session)
    event = service.start(task.id, actor_id=SUPERVISOR)
    assert event.actor_role == ActorRole.SUPERVISOR.value


@pytest.mark.pg
@pytest.mark.parametrize('actor', [EXECUTOR, DELEGATE])
def test_reopen_requires_supervisor(
    db_session: Session, make_task: Any, actor: str
) -> None:
    '''reopen 仅主管：执行人 / 被委托人 → 403。'''

    task = make_task(status=TaskStatus.DONE.value)
    service = SopService(db_session)
    with pytest.raises(PermissionDeniedError) as exc:
        service.reopen(task.id, actor_id=actor)
    assert exc.value.status_code == 403


@pytest.mark.pg
def test_supervisor_reopen_returns_to_todo(
    db_session: Session, make_task: Any
) -> None:
    '''主管 reopen：done → todo。'''

    task = make_task(status=TaskStatus.DONE.value)
    service = SopService(db_session)
    event = service.reopen(task.id, actor_id=SUPERVISOR)
    assert event.from_status == TaskStatus.DONE.value
    assert event.to_status == TaskStatus.TODO.value


@pytest.mark.pg
def test_outsider_cannot_complete(
    db_session: Session, make_task: Any
) -> None:
    '''非执行人 complete → 403。'''

    task = make_task(status=TaskStatus.IN_PROGRESS.value)
    service = SopService(db_session)
    with pytest.raises(PermissionDeniedError):
        service.complete(
            task.id,
            actor_id=OUTSIDER,
            output={},
            checklist_state={'check-a': True},
        )


@pytest.mark.pg
def test_permission_denied_does_not_write_event(
    db_session: Session, make_task: Any
) -> None:
    '''403 时不产生事件，状态不变。'''

    task = make_task(status=TaskStatus.TODO.value)
    service = SopService(db_session)
    with pytest.raises(PermissionDeniedError):
        service.start(task.id, actor_id=OUTSIDER)
    db_session.refresh(task)
    assert task.status == TaskStatus.TODO.value
    assert service.list_events(task.id) == []