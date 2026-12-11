"""必填检查项判定（AC4）。"""

from __future__ import annotations

from typing import Any, Dict, List

from app.sop.errors import BusinessRuleError


def missing_required(
    required_checklist: List[Dict[str, Any]], checklist_state: Any
) -> List[str]:
    """返回未勾选的必填检查项名称。"""

    required = [
        item.get("name")
        for item in (required_checklist or [])
        if item.get("required", True) and item.get("name")
    ]
    if not required:
        return []
    state = checklist_state if isinstance(checklist_state, dict) else {}
    missing: List[str] = []
    for name in required:
        if not bool(state.get(name)):
            missing.append(str(name))
    return missing


def assert_checklist_complete(
    required_checklist: List[Dict[str, Any]], checklist_state: Any
) -> None:
    """必填检查项未全部勾选时抛 422。"""

    missing = missing_required(required_checklist, checklist_state)
    if missing:
        raise BusinessRuleError(
            "必填检查项未全部勾选，无法完成该步骤",
            detail={"missing_checklist_items": missing},
        )