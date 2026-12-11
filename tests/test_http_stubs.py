"""S2-AUDIT / S3-SOP-010 对接桩的可见防护：https-only、超时、失败映射与事务回滚。

默认配置（SOP_AUDIT_MODE=db / SOP_OUTPUT_VALIDATOR_MODE=local）下**零外发**；
只有显式切到 http 才会转发，转发失败必须 502/503 且不留半提交状态。
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Dict, List

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import HttpAuditSink
from app.db.models import SopTask, SopTaskEvent
from app.sop.errors import RemoteServiceFailed, RemoteServiceUnavailable
from app.sop.output_validator import HttpOutputValidator
from app.sop.service import SopService, build_sop_service
from tests.conftest import EXECUTOR

AUDIT_URL = "https://audit.internal.test"
VALIDATOR_URL = "https://sop-forms.internal.test"


class FakeResponse:
    """最小可用的 urlopen 返回值替身。"""

    def __init__(self, status: int = 200, body: bytes = b"{}") -> None:
        self.status = status
        self._body = body

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *exc: Any) -> bool:
        return False

    def read(self) -> bytes:
        return self._body


class UrlopenRecorder:
    """记录所有出站调用，用于断言地址、超时与载荷。"""

    def __init__(self, response: FakeResponse) -> None:
        self.response = response
        self.calls: List[Dict[str, Any]] = []

    def __call__(self, request: Any, timeout: float = None, **kwargs: Any) -> FakeResponse:
        self.calls.append(
            {
                "url": request.full_url,
                "timeout": timeout,
                "method": request.get_method(),
                "body": request.data,
            }
        )
        return self.response


def test_plain_http_base_url_is_rejected() -> None:
    """http:// 默认被拒（避免明文外发），显式开关才放行。"""

    with pytest.raises(ValueError):
        HttpAuditSink("http://audit.internal.test")
    with pytest.raises(ValueError):
        HttpOutputValidator("http://sop-forms.internal.test")
    assert HttpAuditSink(
        "http://audit.internal.test", allow_insecure=True
    ).timeout_seconds == 3.0


def test_audit_forwarding_carries_timeout_and_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """转发时带超时、走 https、载荷含事件字段。"""

    recorder = UrlopenRecorder(FakeResponse(200, b"{\"accepted\": true}"))
    monkeypatch.setattr(urllib.request, "urlopen", recorder)
    sink = HttpAuditSink(AUDIT_URL, 2.5)
    result = sink.record(
        org_id="11111111-1111-4111-8111-111111111111",
        site_id="22222222-2222-4222-8222-222222222222",
        action="sop.task.start",
        actor_id=EXECUTOR,
        subject_type="sop_task",
        subject_id="33333333-3333-4333-8333-333333333333",
        before_state={"status": "todo"},
        after_state={"status": "in_progress"},
    )
    assert result["accepted"] is True
    call = recorder.calls[0]
    assert call["url"] == AUDIT_URL + "/api/v1/audit/events"
    assert call["timeout"] == 2.5
    assert call["method"] == "POST"
    payload = json.loads(call["body"].decode("utf-8"))
    assert payload["action"] == "sop.task.start"
    assert payload["after_state"] == {"status": "in_progress"}


def test_audit_unreachable_maps_503(monkeypatch: pytest.MonkeyPatch) -> None:
    """连接失败 → 503 remote_service_unavailable。"""

    def _boom(*args: Any, **kwargs: Any) -> Any:
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", _boom)
    sink = HttpAuditSink(AUDIT_URL)
    with pytest.raises(RemoteServiceUnavailable) as exc:
        sink.record(
            org_id="11111111-1111-4111-8111-111111111111",
            site_id="22222222-2222-4222-8222-222222222222",
            action="sop.task.start",
            actor_id=EXECUTOR,
            subject_type="sop_task",
            subject_id="33333333-3333-4333-8333-333333333333",
        )
    assert exc.value.status_code == 503
    assert exc.value.code == "remote_service_unavailable"
    assert exc.value.detail["timeout_seconds"] == 3.0


def test_audit_5xx_maps_502(monkeypatch: pytest.MonkeyPatch) -> None:
    """远端 5xx → 502 remote_service_failed。"""

    def _boom(*args: Any, **kwargs: Any) -> Any:
        raise urllib.error.HTTPError(AUDIT_URL, 500, "server error", {}, None)

    monkeypatch.setattr(urllib.request, "urlopen", _boom)
    sink = HttpAuditSink(AUDIT_URL)
    with pytest.raises(RemoteServiceFailed) as exc:
        sink.record(
            org_id="11111111-1111-4111-8111-111111111111",
            site_id="22222222-2222-4222-8222-222222222222",
            action="sop.task.start",
            actor_id=EXECUTOR,
            subject_type="sop_task",
            subject_id="33333333-3333-4333-8333-333333333333",
        )
    assert exc.value.status_code == 502


def test_default_mode_never_calls_network(
    monkeypatch: pytest.MonkeyPatch, db_session: Session, make_task: Any
) -> None:
    """默认本地模式：把 urlopen 换成「一调用就炸」，complete 仍成功 → 零外发。"""

    def _forbidden(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("默认配置下不允许任何出站调用")

    monkeypatch.setattr(urllib.request, "urlopen", _forbidden)
    monkeypatch.delenv("SOP_AUDIT_MODE", raising=False)
    monkeypatch.delenv("SOP_OUTPUT_VALIDATOR_MODE", raising=False)
    task = make_task(status="in_progress", output_form={})
    service = build_sop_service(db_session)
    event = service.complete(
        task.id, actor_id=EXECUTOR, output=None, checklist_state={"check-a": True}
    )
    assert event.to_status == "done"


@pytest.mark.pg
def test_audit_failure_rolls_back_transaction(
    client: TestClient,
    db_session: Session,
    make_task: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """审计转发失败 → 503，且任务状态与事件表零变更（事务回滚）。"""

    def _boom(*args: Any, **kwargs: Any) -> Any:
        raise urllib.error.URLError("audit down")

    monkeypatch.setattr(urllib.request, "urlopen", _boom)
    monkeypatch.setenv("SOP_AUDIT_MODE", "http")
    monkeypatch.setenv("SOP_AUDIT_BASE_URL", AUDIT_URL)
    task = make_task(status="todo")
    resp = client.post(f"/api/sop/tasks/{task.id}/start", headers={"X-Actor-Id": EXECUTOR})
    assert resp.status_code == 503
    assert resp.json()["code"] == "remote_service_unavailable"
    db_session.expire_all()
    fresh = db_session.get(SopTask, task.id)
    assert fresh is not None and fresh.status == "todo"
    events = db_session.scalar(
        select(func.count()).select_from(SopTaskEvent).where(SopTaskEvent.task_id == task.id)
    )
    assert events == 0


@pytest.mark.pg
def test_validator_failure_rolls_back_transaction(
    client: TestClient,
    db_session: Session,
    make_task: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """表单校验转发失败 → 503，任务仍停留 in_progress。"""

    def _boom(*args: Any, **kwargs: Any) -> Any:
        raise urllib.error.URLError("validator down")

    monkeypatch.setattr(urllib.request, "urlopen", _boom)
    monkeypatch.setenv("SOP_OUTPUT_VALIDATOR_MODE", "http")
    monkeypatch.setenv("SOP_OUTPUT_VALIDATOR_BASE_URL", VALIDATOR_URL)
    task = make_task(status="in_progress", output_form={})
    resp = client.post(
        f"/api/sop/tasks/{task.id}/complete",
        headers={"X-Actor-Id": EXECUTOR},
        json={"output": {}, "checklist_state": {"check-a": True}},
    )
    assert resp.status_code == 503
    db_session.expire_all()
    fresh = db_session.get(SopTask, task.id)
    assert fresh is not None and fresh.status == "in_progress"


@pytest.mark.pg
def test_validator_http_mode_passes_when_remote_accepts(
    client: TestClient,
    db_session: Session,
    make_task: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """远端判定 valid=true → 流转成功，且请求带超时。"""

    recorder = UrlopenRecorder(FakeResponse(200, b"{\"valid\": true}"))
    monkeypatch.setattr(urllib.request, "urlopen", recorder)
    monkeypatch.setenv("SOP_OUTPUT_VALIDATOR_MODE", "http")
    monkeypatch.setenv("SOP_OUTPUT_VALIDATOR_BASE_URL", VALIDATOR_URL)
    monkeypatch.setenv("SOP_VALIDATOR_TIMEOUT_SECONDS", "1.5")
    task = make_task(status="in_progress", output_form={})
    resp = client.post(
        f"/api/sop/tasks/{task.id}/complete",
        headers={"X-Actor-Id": EXECUTOR},
        json={"output": {}, "checklist_state": {"check-a": True}},
    )
    assert resp.status_code == 200
    assert recorder.calls[0]["url"] == VALIDATOR_URL + "/api/v1/sop/output-forms/validate"
    assert recorder.calls[0]["timeout"] == 1.5


@pytest.mark.pg
def test_validator_http_mode_maps_invalid_to_422(
    client: TestClient,
    db_session: Session,
    make_task: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """远端判定 valid=false → 422（业务规则），不是 5xx。"""

    body = b"{\"valid\": false, \"violations\": [{\"field\": \"note\", \"issue\": \"required_missing\"}]}"
    recorder = UrlopenRecorder(FakeResponse(200, body))
    monkeypatch.setattr(urllib.request, "urlopen", recorder)
    monkeypatch.setenv("SOP_OUTPUT_VALIDATOR_MODE", "http")
    monkeypatch.setenv("SOP_OUTPUT_VALIDATOR_BASE_URL", VALIDATOR_URL)
    task = make_task(status="in_progress", output_form={})
    resp = client.post(
        f"/api/sop/tasks/{task.id}/complete",
        headers={"X-Actor-Id": EXECUTOR},
        json={"output": {}, "checklist_state": {"check-a": True}},
    )
    assert resp.status_code == 422
    assert resp.json()["detail"]["violations"][0]["field"] == "note"
