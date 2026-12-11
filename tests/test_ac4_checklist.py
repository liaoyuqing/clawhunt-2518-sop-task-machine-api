"""AC4：必填检查项未勾选时 complete 返回 422。"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.sop.enums import TaskStatus
from app.sop.errors import BusinessRuleError
from app.sop.service import SopService
from tests.conftest import EXECUTOR

CHECKLIST = [
    {'name': 'check-a', 'required': True},
    {'name': 'check-b', 'required': True},
    {'name': 'check-opt', 'required': False},
]


@pytest.mark.pg
@pytest.mark.parametrize(
    'checklist_state',
    [
        None,
        {},
        {'check-a': True},
        {'check-a': True, 'check-b': False},
        {'check-b': True},
    ],
)
def test_complete_with_missing_required_checklist_returns_422(
    db_session: Session, make_task: Any, checklist_state: Any
) -> None:
    '''必填检查项未全部勾选 → 422。'''

    task = make_task(
        status=TaskStatus.IN_PROGRESS.value,
        required_checklist=CHECKLIST,
    )
    service = SopService(db_session)
    with pytest.raises(BusinessRuleError) as exc:
        service.complete(
            task.id,
            actor_id=EXECUTOR,
            output={},
            checklist_state=checklist_state,
        )
    assert exc.value.status_code == 422
    assert exc.value.detail['missing_checklist_items']


@pytest.mark.pg
def test_complete_with_all_required_checked_succeeds(
    db_session: Session, make_task: Any
) -> None:
    '''必填检查项全部勾选 → 200。'''

    task = make_task(
        status=TaskStatus.IN_PROGRESS.value,
        required_checklist=CHECKLIST,
    )
    service = SopService(db_session)
    event = service.complete(
        task.id,
        actor_id=EXECUTOR,
        output={},
        checklist_state={'check-a': True, 'check-b': True},
    )
    assert event.to_status == TaskStatus.DONE.value


@pytest.mark.pg
def test_optional_checklist_not_required(
    db_session: Session, make_task: Any
) -> None:
    '''非必填检查项不参与判定。'''

    task = make_task(
        status=TaskStatus.IN_PROGRESS.value,
        required_checklist=CHECKLIST,
    )
    service = SopService(db_session)
    event = service.complete(
        task.id,
        actor_id=EXECUTOR,
        output={},
        checklist_state={'check-a': True, 'check-b': True},
    )
    assert event.checklist_state == {'check-a': True, 'check-b': True}


@pytest.mark.pg
def test_output_form_validation_returns_422(
    db_session: Session, make_task: Any
) -> None:
    '''output 不通过步骤输出表单校验 → 422（S3-SOP-010 对接点）。'''

    task = make_task(
        status=TaskStatus.IN_PROGRESS.value,
        required_checklist=CHECKLIST,
        output_form={
            'fields': [
                {'name': 'result_url', 'type': 'string', 'required': True},
            ]
        },
    )
    service = SopService(db_session)
    with pytest.raises(BusinessRuleError) as exc:
        service.complete(
            task.id,
            actor_id=EXECUTOR,
            output={},
            checklist_state={'check-a': True, 'check-b': True},
        )
    assert exc.value.status_code == 422


@pytest.mark.pg
def test_checklist_failure_leaves_state_and_no_event(
    db_session: Session, make_task: Any
) -> None:
    '''422 时状态不变且不产生事件。'''

    task = make_task(
        status=TaskStatus.IN_PROGRESS.value,
        required_checklist=CHECKLIST,
    )
    service = SopService(db_session)
    with pytest.raises(BusinessRuleError):
        service.complete(
            task.id,
            actor_id=EXECUTOR,
            output={},
            checklist_state={},
        )
    db_session.refresh(task)
    assert task.status == TaskStatus.IN_PROGRESS.value
    assert service.list_events(task.id) == []