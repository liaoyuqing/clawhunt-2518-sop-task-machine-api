"""AC2：跳过未填原因或原因少于 5 个字返回 422。"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.sop.enums import TaskStatus
from app.sop.errors import BusinessRuleError
from app.sop.service import MIN_REASON_LENGTH, SopService
from tests.conftest import EXECUTOR


@pytest.mark.pg
@pytest.mark.parametrize('reason', [None, '', '   '])
def test_skip_without_reason_returns_422(
    db_session: Session, make_task: Any, reason: Any
) -> None:
    '''未填原因 → 422。'''

    task = make_task(status=TaskStatus.TODO.value, skippable=True)
    service = SopService(db_session)
    with pytest.raises(BusinessRuleError) as exc:
        service.skip(task.id, actor_id=EXECUTOR, reason=reason)
    assert exc.value.status_code == 422
    assert exc.value.detail['issue'] == 'missing'


@pytest.mark.pg
@pytest.mark.parametrize('reason', ['原因', '四个字', '四个字符'])
def test_skip_with_short_reason_returns_422(
    db_session: Session, make_task: Any, reason: str
) -> None:
    '''原因少于 5 个字 → 422。'''

    task = make_task(status=TaskStatus.TODO.value, skippable=True)
    service = SopService(db_session)
    with pytest.raises(BusinessRuleError) as exc:
        service.skip(task.id, actor_id=EXECUTOR, reason=reason)
    assert exc.value.status_code == 422
    assert exc.value.detail['issue'] == 'too_short'
    assert exc.value.detail['actual_length'] < MIN_REASON_LENGTH


@pytest.mark.pg
def test_skip_with_five_chars_succeeds(
    db_session: Session, make_task: Any
) -> None:
    '''恰好 5 个字 → 通过。'''

    task = make_task(status=TaskStatus.TODO.value, skippable=True)
    service = SopService(db_session)
    event = service.skip(task.id, actor_id=EXECUTOR, reason='流程已确认跳过')
    assert event.to_status == TaskStatus.SKIPPED.value


@pytest.mark.pg
def test_skip_on_non_skippable_task_returns_422(
    db_session: Session, make_task: Any
) -> None:
    '''非 skippable 步骤跳过 → 422。'''

    task = make_task(status=TaskStatus.TODO.value, skippable=False)
    service = SopService(db_session)
    with pytest.raises(BusinessRuleError) as exc:
        service.skip(task.id, actor_id=EXECUTOR, reason='流程已确认跳过')
    assert exc.value.status_code == 422


@pytest.mark.pg
def test_block_reason_rules_match_skip(
    db_session: Session, make_task: Any
) -> None:
    '''block 的原因规则与 skip 一致：缺失或过短 → 422。'''

    from datetime import date

    task = make_task(status=TaskStatus.TODO.value)
    service = SopService(db_session)
    with pytest.raises(BusinessRuleError) as exc:
        service.block(
            task.id,
            actor_id=EXECUTOR,
            reason='短',
            expected_unblock_date=date(2026, 12, 31),
        )
    assert exc.value.status_code == 422
    with pytest.raises(BusinessRuleError) as exc2:
        service.block(
            task.id,
            actor_id=EXECUTOR,
            reason='足够长度的原因',
            expected_unblock_date=None,
        )
    assert exc2.value.status_code == 422


@pytest.mark.pg
def test_short_reason_does_not_change_state_or_write_event(
    db_session: Session, make_task: Any
) -> None:
    '''校验失败时任务状态不变，且不产生事件。'''

    task = make_task(status=TaskStatus.TODO.value, skippable=True)
    service = SopService(db_session)
    with pytest.raises(BusinessRuleError):
        service.skip(task.id, actor_id=EXECUTOR, reason='短')
    db_session.refresh(task)
    assert task.status == TaskStatus.TODO.value
    assert service.list_events(task.id) == []