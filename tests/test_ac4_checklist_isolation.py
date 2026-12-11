"""AC4 专项：必填检查项校验与 output 表单校验是两条独立校验线。

反例证明 checklist_state 的必填勾选校验由本服务本地完成（app/sop/checklist.py），
不经过 output_validator（S3-SOP-010 对接点），也不依赖任何外部服务。
"""

from __future__ import annotations

from typing import Any, Dict, List

import pytest
from sqlalchemy.orm import Session

from app.sop.errors import BusinessRuleError
from app.sop.service import SopService

CHECKLIST: List[Dict[str, Any]] = [
    {"name": "check-a", "required": True},
    {"name": "check-b", "required": True},
    {"name": "check-opt", "required": False},
]


class ExplodingValidator:
    """一旦被调用就断言失败：用于证明 checklist 校验不经过 output 校验器。"""

    def __init__(self) -> None:
        self.calls = 0

    def validate(self, output_form: Dict[str, Any], output: Any) -> None:
        self.calls += 1
        raise AssertionError("checklist 校验不应触碰 output_validator")


class RecordingValidator:
    """只记录调用次数，不做判定。"""

    def __init__(self) -> None:
        self.calls = 0
        self.payloads: List[Any] = []

    def validate(self, output_form: Dict[str, Any], output: Any) -> None:
        self.calls += 1
        self.payloads.append((output_form, output))


@pytest.mark.pg
@pytest.mark.parametrize(
    "checklist_state,missing",
    [
        ({}, ["check-a", "check-b"]),
        ({"check-a": True}, ["check-b"]),
        ({"check-a": False, "check-b": False}, ["check-a", "check-b"]),
        ({"check-a": True, "check-b": True, "check-opt": False}, []),
        ({"check-a": True, "check-b": True, "check-x": False}, []),
    ],
)
def test_missing_required_checklist_returns_422_with_exact_keys(
    db_session: Session,
    make_task: Any,
    checklist_state: Dict[str, Any],
    missing: List[str],
) -> None:
    """缺必填项 → 422 且 detail 精确回传缺失 key；选填未勾不算缺失。"""

    task = make_task(
        status="in_progress",
        required_checklist=CHECKLIST,
        output_form={},
    )
    service = SopService(db_session)
    if missing:
        with pytest.raises(BusinessRuleError) as exc:
            service.complete(
                task.id,
                actor_id="user-executor-001",
                output=None,
                checklist_state=checklist_state,
            )
        assert exc.value.status_code == 422
        assert exc.value.code == "business_rule_violation"
        assert exc.value.detail["missing_checklist_items"] == missing
    else:
        event = service.complete(
            task.id,
            actor_id="user-executor-001",
            output=None,
            checklist_state=checklist_state,
        )
        assert event.to_status == "done"
        assert event.checklist_state == checklist_state


@pytest.mark.pg
def test_checklist_runs_without_output_validator(
    db_session: Session, make_task: Any
) -> None:
    """把 output_validator 换成「一调用就炸」的桩，缺必填项仍返回 422。"""

    task = make_task(
        status="in_progress",
        required_checklist=CHECKLIST,
        output_form={"fields": [{"name": "note", "type": "string", "required": True}]},
    )
    exploding = ExplodingValidator()
    service = SopService(db_session, output_validator=exploding)
    with pytest.raises(BusinessRuleError) as exc:
        service.complete(
            task.id,
            actor_id="user-executor-001",
            output={"note": "填写内容"},
            checklist_state={},
        )
    assert exc.value.status_code == 422
    assert exc.value.detail["missing_checklist_items"] == ["check-a", "check-b"]
    assert exploding.calls == 0, "checklist 校验先于 output 校验，且与其完全独立"
    db_session.refresh(task)
    assert task.status == "in_progress", "失败后任务状态不变"


@pytest.mark.pg
def test_full_checklist_passes_and_calls_output_validator_once(
    db_session: Session, make_task: Any
) -> None:
    """全勾选 → 通过；output_validator 只负责 output 字段，已被调用且仅一次。"""

    output_form = {"fields": [{"name": "note", "type": "string", "required": True}]}
    task = make_task(
        status="in_progress",
        required_checklist=CHECKLIST,
        output_form=output_form,
    )
    recording = RecordingValidator()
    service = SopService(db_session, output_validator=recording)
    event = service.complete(
        task.id,
        actor_id="user-executor-001",
        output={"note": "填写内容"},
        checklist_state={"check-a": True, "check-b": True},
    )
    assert event.to_status == "done"
    assert recording.calls == 1
    assert recording.payloads[0][1] == {"note": "填写内容"}
    assert event.checklist_state == {"check-a": True, "check-b": True}
    db_session.refresh(task)
    assert task.status == "done"
    assert task.checklist_state == {"check-a": True, "check-b": True}


@pytest.mark.pg
def test_optional_checklist_item_may_stay_unchecked(
    db_session: Session, make_task: Any
) -> None:
    """选填项未勾选不阻塞 complete。"""

    task = make_task(status="in_progress", required_checklist=CHECKLIST, output_form={})
    service = SopService(db_session)
    event = service.complete(
        task.id,
        actor_id="user-executor-001",
        output=None,
        checklist_state={"check-a": True, "check-b": True},
    )
    assert event.to_status == "done"
    assert "check-opt" not in (event.checklist_state or {})


@pytest.mark.pg
def test_output_validation_still_rejects_bad_output(
    db_session: Session, make_task: Any
) -> None:
    """两条校验线独立：checklist 全勾但 output 不合表单 → 仍 422。"""

    task = make_task(
        status="in_progress",
        required_checklist=CHECKLIST,
        output_form={"fields": [{"name": "note", "type": "string", "required": True}]},
    )
    service = SopService(db_session)
    with pytest.raises(BusinessRuleError) as exc:
        service.complete(
            task.id,
            actor_id="user-executor-001",
            output={},
            checklist_state={"check-a": True, "check-b": True},
        )
    assert exc.value.detail["violations"][0]["field"] == "note"
