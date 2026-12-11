"""审计日志落库实现（S2-AUDIT 未就绪时的本地实现）。"""

from __future__ import annotations

from typing import Any, Dict, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.db.models import AuditLog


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
    """S2-AUDIT 对接桩：接口已固定，实现留待该工单交付后替换。"""

    def __init__(self, base_url: str, timeout_seconds: float = 3.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds

    def record(self, **kwargs: Any) -> Dict[str, Any]:
        """对接点：POST {base_url}/api/v1/audit/events。"""

        raise NotImplementedError(
            "S2-AUDIT 审计服务未接入：请设置 SOP_AUDIT_MODE=db 使用本地落库实现"
        )