"""审计日志：本地落库（默认）+ S2-AUDIT HTTP 转发（受控）。"""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from typing import Any, Dict, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.db.models import AuditLog
from app.sop.errors import RemoteServiceFailed, RemoteServiceUnavailable

DEFAULT_TIMEOUT_SECONDS = 3.0
AUDIT_PATH = "/api/v1/audit/events"


def assert_secure_base_url(base_url: str, *, allow_insecure: bool) -> str:
    """只允许 https；http 必须显式开关才放行（防止明文外发）。"""

    cleaned = (base_url or "").strip().rstrip("/")
    if not cleaned:
        raise ValueError("审计服务地址为空")
    lowered = cleaned.lower()
    if lowered.startswith("https://"):
        return cleaned
    if lowered.startswith("http://") and allow_insecure:
        return cleaned
    raise ValueError(
        "只允许 https 的审计服务地址；如确需 http 必须显式设置 SOP_ALLOW_INSECURE_HTTP=1"
    )


class DbAuditSink:
    """把审计事件写入 audit_log 表。"""

    def __init__(self, session: Session) -> None:
        self._session = session

    def record(
        self,
        *,
        org_id: UUID,
        site_id: UUID,
        action: str,
        actor_id: str,
        subject_type: str,
        subject_id: str,
        before_state: Optional[Dict[str, Any]] = None,
        after_state: Optional[Dict[str, Any]] = None,
    ) -> AuditLog:
        entry = AuditLog(
            org_id=org_id,
            site_id=site_id,
            action=action,
            actor_id=actor_id,
            subject_type=subject_type,
            subject_id=subject_id,
            before_state=before_state,
            after_state=after_state,
            created_by=actor_id,
        )
        self._session.add(entry)
        self._session.flush()
        return entry


class HttpAuditSink:
    """S2-AUDIT 转发实现：https-only + 超时 + 失败即抛（触发事务回滚）。

    对接点：POST {base_url}/api/v1/audit/events。
    审计写入失败时绝不吞异常：异常上抛后请求事务整体回滚，不留半提交状态。
    """

    def __init__(
        self,
        base_url: str,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        *,
        allow_insecure: bool = False,
    ) -> None:
        self._base_url = assert_secure_base_url(base_url, allow_insecure=allow_insecure)
        self._timeout = float(timeout_seconds)

    @property
    def timeout_seconds(self) -> float:
        return self._timeout

    def record(self, **kwargs: Any) -> Dict[str, Any]:
        """转发一条审计事件；任何失败都抛 SopError（503/502）。"""

        payload = {
            "org_id": str(kwargs.get("org_id")),
            "site_id": str(kwargs.get("site_id")),
            "action": kwargs.get("action"),
            "actor_id": kwargs.get("actor_id"),
            "subject_type": kwargs.get("subject_type"),
            "subject_id": str(kwargs.get("subject_id")),
            "before_state": kwargs.get("before_state"),
            "after_state": kwargs.get("after_state"),
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            self._base_url + AUDIT_PATH,
            data=body,
            method="POST",
            headers={"Content-Type": "application/json; charset=utf-8"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                status = int(getattr(response, "status", 200))
                raw = response.read()
        except urllib.error.HTTPError as exc:
            raise RemoteServiceFailed(
                "S2-AUDIT 返回错误状态，事务已回滚",
                detail={"status": exc.code, "endpoint": AUDIT_PATH},
            ) from exc
        except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
            raise RemoteServiceUnavailable(
                "S2-AUDIT 不可达或超时，事务已回滚",
                detail={
                    "endpoint": AUDIT_PATH,
                    "timeout_seconds": self._timeout,
                    "reason": type(exc).__name__,
                },
            ) from exc
        if status >= 500:
            raise RemoteServiceFailed(
                "S2-AUDIT 返回 5xx，事务已回滚",
                detail={"status": status, "endpoint": AUDIT_PATH},
            )
        try:
            return json.loads(raw.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            return {"status": status}
