"""状态机离线套件：不连数据库、不读任何环境变量，纯函数断言 30 组合矩阵。

这组用例证明「确定性状态机」本身可离线复现，不依赖 PostgreSQL / Redis / 任何 SOP_* 变量：
    python -m pytest tests/test_state_machine_offline.py -q     # 无需任何环境变量即可 exit 0
"""

from __future__ import annotations

from typing import List, Tuple

import pytest

from app.sop.enums import TaskStatus, TransitionAction
from app.sop.errors import IllegalTransitionError
from app.sop.state_machine import (
    LEGAL_TRANSITIONS,
    SUPERVISOR_ONLY_ACTIONS,
    full_transition_matrix,
    is_legal,
    legal_targets,
    target_of,
)

STATUSES: List[TaskStatus] = list(TaskStatus)
ACTIONS: List[TransitionAction] = list(TransitionAction)
COMBOS: List[Tuple[TaskStatus, TransitionAction]] = [
    (status, action) for status in STATUSES for action in ACTIONS
]


def test_matrix_invariants_are_pinned() -> None:
    """把矩阵不变量写死：5 状态 × 6 动作 = 30 组合，其中合法 9 条、非法 21 条。"""

    assert len(STATUSES) == 5
    assert len(ACTIONS) == 6
    assert len(COMBOS) == 30
    assert len(LEGAL_TRANSITIONS) == 9
    legal = [combo for combo in COMBOS if combo in LEGAL_TRANSITIONS]
    illegal = [combo for combo in COMBOS if combo not in LEGAL_TRANSITIONS]
    assert len(legal) == 9
    assert len(illegal) == 21
    assert len(legal) + len(illegal) == len(COMBOS)


def test_status_and_action_values_are_stable() -> None:
    """状态与动作的对外取值固定，避免枚举漂移导致接口契约变化。"""

    assert [s.value for s in STATUSES] == [
        "todo",
        "in_progress",
        "done",
        "skipped",
        "blocked",
    ]
    assert [a.value for a in ACTIONS] == [
        "start",
        "complete",
        "skip",
        "block",
        "unblock",
        "reopen",
    ]


@pytest.mark.parametrize("status,action", COMBOS)
def test_every_combo_is_legal_iff_in_matrix(
    status: TaskStatus, action: TransitionAction
) -> None:
    """30 组合逐一断言：is_legal 与 LEGAL_TRANSITIONS 完全一致。"""

    expected = (status, action) in LEGAL_TRANSITIONS
    assert is_legal(status, action) is expected


@pytest.mark.parametrize("status,action", COMBOS)
def test_combo_outcome_matches_matrix(
    status: TaskStatus, action: TransitionAction
) -> None:
    """30 组合逐一给出确定结果：合法返回目标状态，非法抛 409；不跳过任何组合。"""

    if (status, action) in LEGAL_TRANSITIONS:
        assert target_of(status, action) is LEGAL_TRANSITIONS[(status, action)]
        return
    with pytest.raises(IllegalTransitionError) as exc:
        target_of(status, action)
    assert exc.value.status_code == 409
    assert exc.value.code == "illegal_transition"
    assert exc.value.detail["from_status"] == status.value
    assert exc.value.detail["action"] == action.value


def test_full_matrix_export_matches_transitions() -> None:
    """导出的矩阵表与 LEGAL_TRANSITIONS 逐格一致（证据文件的唯一来源）。"""

    matrix = full_transition_matrix()
    assert list(matrix.keys()) == [s.value for s in STATUSES]
    for status in STATUSES:
        assert list(matrix[status.value].keys()) == [a.value for a in ACTIONS]
        for action in ACTIONS:
            expected = (status, action) in LEGAL_TRANSITIONS
            cell = matrix[status.value][action.value]
            if expected:
                assert cell == LEGAL_TRANSITIONS[(status, action)].value
            else:
                assert cell == "illegal"


def test_supervisor_only_action_is_reopen() -> None:
    """只有 reopen 是主管专属动作。"""

    assert set(SUPERVISOR_ONLY_ACTIONS) == {TransitionAction.REOPEN}


def test_legal_targets_per_status() -> None:
    """每个状态的合法出边集合固定（阻止误加边）。"""

    assert {t.value for t in legal_targets(TaskStatus.TODO)} == {
        "in_progress",
        "skipped",
        "blocked",
    }
    assert {t.value for t in legal_targets(TaskStatus.IN_PROGRESS)} == {
        "done",
        "skipped",
        "blocked",
    }
    assert {t.value for t in legal_targets(TaskStatus.BLOCKED)} == {"in_progress"}
    assert {t.value for t in legal_targets(TaskStatus.DONE)} == {"todo"}
    assert {t.value for t in legal_targets(TaskStatus.SKIPPED)} == {"todo"}

