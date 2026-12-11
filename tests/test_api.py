"""HTTP 接口层测试：状态码与错误体。"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import DELEGATE, EXECUTOR, OUTSIDER, SUPERVISOR


def _headers(actor: str) -> dict:
    return {'X-Actor-Id': actor}


@pytest.mark.pg
def test_start_endpoint_returns_200(
    client: TestClient, make_task: Any
) -> None:
    '''POST /api/sop/tasks/{id}/start → 200。'''

    task = make_task()
    resp = client.post(f'/api/sop/tasks/{task.id}/start', headers=_headers(EXECUTOR))
    assert resp.status_code == 200
    body = resp.json()
    assert body['task']['status'] == 'in_progress'
    assert body['event']['action'] == 'start'


@pytest.mark.pg
def test_illegal_transition_returns_409(
    client: TestClient, make_task: Any
) -> None:
    '''非法流转 → 409。'''

    task = make_task(status='done')
    resp = client.post(f'/api/sop/tasks/{task.id}/start', headers=_headers(EXECUTOR))
    assert resp.status_code == 409
    assert resp.json()['code'] == 'illegal_transition'


@pytest.mark.pg
def test_skip_short_reason_returns_422(
    client: TestClient, make_task: Any
) -> None:
    '''skip 原因过短 → 422。'''

    task = make_task(skippable=True)
    resp = client.post(
        f'/api/sop/tasks/{task.id}/skip',
        headers=_headers(EXECUTOR),
        json={'reason': '短'},
    )
    assert resp.status_code == 422
    assert resp.json()['code'] == 'business_rule_violation'


@pytest.mark.pg
def test_outsider_returns_403(
    client: TestClient, make_task: Any
) -> None:
    '''非执行人 → 403。'''

    task = make_task()
    resp = client.post(f'/api/sop/tasks/{task.id}/start', headers=_headers(OUTSIDER))
    assert resp.status_code == 403
    assert resp.json()['code'] == 'forbidden'


@pytest.mark.pg
def test_delegate_can_start_via_api(
    client: TestClient, make_task: Any
) -> None:
    '''被委托人 → 200。'''

    task = make_task(delegate_id=DELEGATE)
    resp = client.post(f'/api/sop/tasks/{task.id}/start', headers=_headers(DELEGATE))
    assert resp.status_code == 200


@pytest.mark.pg
def test_complete_missing_checklist_returns_422(
    client: TestClient, make_task: Any
) -> None:
    '''必填检查项未勾选 → 422。'''

    task = make_task(status='in_progress')
    resp = client.post(
        f'/api/sop/tasks/{task.id}/complete',
        headers=_headers(EXECUTOR),
        json={'output': {}, 'checklist_state': {}},
    )
    assert resp.status_code == 422


@pytest.mark.pg
def test_events_endpoint_lists_events(
    client: TestClient, make_task: Any
) -> None:
    '''事件列表接口。'''

    task = make_task(skippable=True)
    client.post(f'/api/sop/tasks/{task.id}/start', headers=_headers(EXECUTOR))
    resp = client.get(f'/api/sop/tasks/{task.id}/events', headers=_headers(EXECUTOR))
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert body[0]['action'] == 'start'


@pytest.mark.pg
def test_reopen_by_supervisor(
    client: TestClient, make_task: Any
) -> None:
    '''主管 reopen → 200，任务回到 todo。'''

    task = make_task(status='done')
    resp = client.post(f'/api/sop/tasks/{task.id}/reopen', headers=_headers(SUPERVISOR))
    assert resp.status_code == 200
    assert resp.json()['task']['status'] == 'todo'


@pytest.mark.pg
def test_reopen_by_executor_returns_403(
    client: TestClient, make_task: Any
) -> None:
    '''执行人 reopen → 403。'''

    task = make_task(status='done')
    resp = client.post(f'/api/sop/tasks/{task.id}/reopen', headers=_headers(EXECUTOR))
    assert resp.status_code == 403


@pytest.mark.pg
def test_missing_actor_header_returns_401(
    client: TestClient, make_task: Any
) -> None:
    '''缺少操作人请求头 → 401。'''

    task = make_task()
    resp = client.post(f'/api/sop/tasks/{task.id}/start')
    assert resp.status_code == 401


@pytest.mark.pg
def test_unknown_task_returns_404(
    client: TestClient
) -> None:
    '''任务不存在 → 404。'''

    import uuid

    resp = client.post(
        f'/api/sop/tasks/{uuid.uuid4()}/start', headers=_headers(EXECUTOR)
    )
    assert resp.status_code == 404