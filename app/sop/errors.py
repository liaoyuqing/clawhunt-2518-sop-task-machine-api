"""业务异常：每个异常自带 HTTP 状态码与错误码。"""

from __future__ import annotations

from typing import Any, Dict, Optional


class SopError(Exception):
    """所有业务异常的基类。"""

    status_code = 500
    code = "internal_error"

    def __init__(self, message: str, detail: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail or {}


class TaskNotFoundError(SopError):
    status_code = 404
    code = "task_not_found"


class PermissionDeniedError(SopError):
    status_code = 403
    code = "forbidden"


class IllegalTransitionError(SopError):
    """当前状态不允许该流转。"""

    status_code = 409
    code = "illegal_transition"


class BusinessRuleError(SopError):
    """请求与步骤定义冲突（原因过短、必填检查项未勾选等）。"""

    status_code = 422
    code = "business_rule_violation"


class RemoteServiceUnavailable(SopError):
    """外部依赖（S2-AUDIT / S3-SOP-010）连接失败或超时。"""

    status_code = 503
    code = "remote_service_unavailable"


class RemoteServiceFailed(SopError):
    """外部依赖返回 5xx 或非法响应。"""

    status_code = 502
    code = "remote_service_failed"
