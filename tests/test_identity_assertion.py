"""身份断言专项：调用者身份不得由客户端单头自称（返修轮 2 的 safety 缺陷）。

覆盖：缺头 401 / 伪造 401 / 篡改 401 / 过期 401 / 重放 401 / 缺密钥 fail closed 503，
以及「签名合法但无权限仍为 403」——签名与授权是两道闸，不得混为一谈。
"""

from __future__ import annotations

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import (
    DELEGATE,
    EXECUTOR,
    OUTSIDER,
    SUPERVISOR,
    TEST_IDENTITY_SECRET,
    sign_headers,
)


def _path(task: Any, action: str = "start") -> str:
    return f"/api/sop/tasks/{task.id}/{action}"


@pytest.mark.pg
def test_bare_actor_header_is_rejected(raw_client: TestClient, make_task: Any) -> None:
    """只带 X-Actor-Id（客户端自称）→ 401，冒名失败。"""

    task = make_task()
    resp = raw_client.post(_path(task), headers={"X-Actor-Id": SUPERVISOR})
    assert resp.status_code == 401
    body = resp.json()
    assert body["code"] == "identity_assertion_missing"
    assert set(body["detail"]["missing_headers"]) == {
        "X-Identity-Timestamp",
        "X-Identity-Nonce",
        "X-Identity-Signature",
    }


@pytest.mark.pg
def test_no_identity_headers_is_rejected(raw_client: TestClient, make_task: Any) -> None:
    """完全不带身份头 → 401。"""

    task = make_task()
    resp = raw_client.post(_path(task))
    assert resp.status_code == 401
    assert resp.json()["code"] == "identity_assertion_missing"


@pytest.mark.pg
def test_valid_signature_is_accepted(raw_client: TestClient, make_task: Any) -> None:
    """签名合法 → 200，动作生效。"""

    task = make_task()
    headers = sign_headers(method="POST", path=_path(task), actor_id=EXECUTOR)
    resp = raw_client.post(_path(task), headers=headers)
    assert resp.status_code == 200
    assert resp.json()["task"]["status"] == "in_progress"


@pytest.mark.pg
def test_actor_swap_is_rejected(raw_client: TestClient, make_task: Any) -> None:
    """用执行人的签名 + 主管的 actor 头冒充主管 → 401 signature_invalid。"""

    task = make_task()
    path = _path(task)
    headers = sign_headers(method="POST", path=path, actor_id=EXECUTOR)
    forged = dict(headers)
    forged["X-Actor-Id"] = SUPERVISOR
    resp = raw_client.post(path, headers=forged)
    assert resp.status_code == 401
    assert resp.json()["code"] == "signature_invalid"


@pytest.mark.pg
def test_wrong_secret_is_rejected(raw_client: TestClient, make_task: Any) -> None:
    """用错误密钥签名 → 401 signature_invalid。"""

    task = make_task()
    path = _path(task)
    headers = sign_headers(
        method="POST", path=path, actor_id=EXECUTOR, secret="not-the-real-key"
    )
    resp = raw_client.post(path, headers=headers)
    assert resp.status_code == 401
    assert resp.json()["code"] == "signature_invalid"


@pytest.mark.pg
@pytest.mark.parametrize("offset", [-3600, 3600])
def test_timestamp_outside_tolerance_is_rejected(
    raw_client: TestClient, make_task: Any, offset: int
) -> None:
    """时间戳超出 ±300 秒窗口 → 401 timestamp_expired。"""

    task = make_task()
    path = _path(task)
    stamp = str(int(time.time()) + offset)
    headers = sign_headers(
        method="POST", path=path, actor_id=EXECUTOR, timestamp=stamp
    )
    resp = raw_client.post(path, headers=headers)
    assert resp.status_code == 401
    assert resp.json()["code"] == "timestamp_expired"


@pytest.mark.pg
def test_nonce_replay_is_rejected(raw_client: TestClient, make_task: Any) -> None:
    """同一 nonce 第二次使用 → 401 nonce_replayed（第一次已消费）。"""

    task = make_task()
    path = _path(task)
    headers = sign_headers(method="POST", path=path, actor_id=EXECUTOR)
    first = raw_client.post(path, headers=headers)
    assert first.status_code == 200
    second = raw_client.post(path, headers=headers)
    assert second.status_code == 401
    assert second.json()["code"] == "nonce_replayed"


@pytest.mark.pg
def test_valid_signature_but_not_participant_is_403(
    raw_client: TestClient, make_task: Any
) -> None:
    """签名合法但不在任务执行人/被委托人/主管中 → 仍为 403（授权语义不变）。"""

    task = make_task()
    path = _path(task)
    headers = sign_headers(method="POST", path=path, actor_id=OUTSIDER)
    resp = raw_client.post(path, headers=headers)
    assert resp.status_code == 403
    assert resp.json()["code"] == "forbidden"


@pytest.mark.pg
def test_supervisor_signature_can_reopen(raw_client: TestClient, make_task: Any) -> None:
    """角色仍以任务记录为准：主管签名 + 主管 actor → reopen 成功。"""

    task = make_task(status="done")
    path = _path(task, "reopen")
    headers = sign_headers(method="POST", path=path, actor_id=SUPERVISOR)
    resp = raw_client.post(path, headers=headers)
    assert resp.status_code == 200
    assert resp.json()["task"]["status"] == "todo"


@pytest.mark.pg
def test_delegatee_signature_is_accepted(raw_client: TestClient, make_task: Any) -> None:
    """被委托人签名 → 可操作（AC3 语义保持）。"""

    task = make_task()
    path = _path(task)
    headers = sign_headers(method="POST", path=path, actor_id=DELEGATE)
    resp = raw_client.post(path, headers=headers)
    assert resp.status_code == 200


@pytest.mark.pg
def test_missing_secret_fails_closed(
    raw_client: TestClient, make_task: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """未配置签名密钥 → 503 identity_secret_missing，绝不静默降级。"""

    task = make_task()
    path = _path(task)
    headers = sign_headers(method="POST", path=path, actor_id=EXECUTOR)
    monkeypatch.delenv("SOP_IDENTITY_HMAC_SECRET", raising=False)
    resp = raw_client.post(path, headers=headers)
    assert resp.status_code == 503
    assert resp.json()["code"] == "identity_secret_missing"


@pytest.mark.pg
def test_signature_is_bound_to_method_and_path(
    raw_client: TestClient, make_task: Any
) -> None:
    """签名绑定方法与路径：把 start 的签名用于 skip → 401。"""

    task = make_task()
    start_path = _path(task, "start")
    skip_path = _path(task, "skip")
    headers = sign_headers(method="POST", path=start_path, actor_id=EXECUTOR)
    resp = raw_client.post(skip_path, headers=headers, json={"reason": "理由足够长"})
    assert resp.status_code == 401
    assert resp.json()["code"] == "signature_invalid"
