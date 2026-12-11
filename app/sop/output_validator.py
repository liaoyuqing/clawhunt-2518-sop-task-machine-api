"""步骤输出表单校验：本地实现（默认）+ S3-SOP-010 HTTP 转发（受控）。

注意：本模块**只校验 output_form 的字段类型/必填**，与 checklist_state 的必填勾选
校验（app/sop/checklist.py）完全无关——两条校验线相互独立，见 docs/design/state-machine.md。
"""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from typing import Any, Dict, List

from app.audit.service import assert_secure_base_url
from app.sop.errors import (
    BusinessRuleError,
    RemoteServiceFailed,
    RemoteServiceUnavailable,
)

DEFAULT_TIMEOUT_SECONDS = 3.0
VALIDATE_PATH = "/api/v1/sop/output-forms/validate"


class LocalOutputValidator:
    """本地校验器：按 output_form 的字段声明做类型与必填校验。"""

    def validate(self, output_form: Dict[str, Any], output: Any) -> None:
        fields: List[Dict[str, Any]] = list(output_form.get("fields") or [])
        if not fields:
            return
        if not isinstance(output, dict):
            raise BusinessRuleError(
                "output 必须为对象，且包含步骤输出表单要求的全部字段",
                detail={"violations": [{"field": "*", "issue": "not_an_object"}]},
            )
        violations: List[Dict[str, Any]] = []
        for spec in fields:
            name = spec.get("name")
            required = bool(spec.get("required", False))
            if name is None:
                continue
            present = name in output and output[name] not in (None, "")
            if required and not present:
                violations.append({"field": name, "issue": "required_missing"})
                continue
            if not present:
                continue
            value = output[name]
            expected = spec.get("type")
            if expected == "string" and not isinstance(value, str):
                violations.append({"field": name, "issue": "type_mismatch"})
            elif expected == "integer" and not isinstance(value, int):
                violations.append({"field": name, "issue": "type_mismatch"})
            elif expected == "number" and not isinstance(value, (int, float)):
                violations.append({"field": name, "issue": "type_mismatch"})
            elif expected == "boolean" and not isinstance(value, bool):
                violations.append({"field": name, "issue": "type_mismatch"})
            elif expected == "array" and not isinstance(value, list):
                violations.append({"field": name, "issue": "type_mismatch"})
            elif expected == "object" and not isinstance(value, dict):
                violations.append({"field": name, "issue": "type_mismatch"})
        if violations:
            raise BusinessRuleError(
                "output 未通过步骤输出表单校验（S3-SOP-010）",
                detail={"violations": violations},
            )




class HttpOutputValidator:
    """S3-SOP-010 转发实现：https-only + 超时 + 失败即抛（触发事务回滚）。

    对接点：POST {base_url}/api/v1/sop/output-forms/validate。
    远端判定不通过 → 422；远端不可达/超时 → 503；远端 5xx → 502。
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

    def validate(self, output_form: Dict[str, Any], output: Any) -> None:
        """把表单与输出转发给 S3-SOP-010；失败不吞异常。"""

        body = json.dumps(
            {"output_form": output_form or {}, "output": output}, ensure_ascii=False
        ).encode("utf-8")
        request = urllib.request.Request(
            self._base_url + VALIDATE_PATH,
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
                "S3-SOP-010 返回错误状态，事务已回滚",
                detail={"status": exc.code, "endpoint": VALIDATE_PATH},
            ) from exc
        except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
            raise RemoteServiceUnavailable(
                "S3-SOP-010 不可达或超时，事务已回滚",
                detail={
                    "endpoint": VALIDATE_PATH,
                    "timeout_seconds": self._timeout,
                    "reason": type(exc).__name__,
                },
            ) from exc
        if status >= 500:
            raise RemoteServiceFailed(
                "S3-SOP-010 返回 5xx，事务已回滚",
                detail={"status": status, "endpoint": VALIDATE_PATH},
            )
        try:
            result = json.loads(raw.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError) as exc:
            raise RemoteServiceFailed(
                "S3-SOP-010 返回非法 JSON", detail={"endpoint": VALIDATE_PATH}
            ) from exc
        if isinstance(result, dict) and result.get("valid") is False:
            raise BusinessRuleError(
                "output 未通过步骤输出表单校验（S3-SOP-010）",
                detail={"violations": result.get("violations") or []},
            )
