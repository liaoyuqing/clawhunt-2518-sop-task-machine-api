"""步骤输出表单校验（S3-SOP-010 对接点）。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from app.sop.errors import BusinessRuleError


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
    """S3-SOP-010 对接桩：接口已固定，实现留待该工单交付后替换。"""

    def __init__(self, base_url: str, timeout_seconds: float = 3.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds

    def validate(self, output_form: Dict[str, Any], output: Any) -> None:
        """对接点：POST {base_url}/api/v1/sop/output-forms/validate。"""

        raise NotImplementedError(
            "S3-SOP-010 输出表单服务未接入：请设置 SOP_OUTPUT_VALIDATOR_MODE=local 使用本地校验器"
        )