"""SOP 待办状态机：合法流转矩阵（AC1 的唯一真源）。"""

from __future__ import annotations

from typing import Dict, FrozenSet, Tuple

from app.sop.enums import TaskStatus, TransitionAction

#: 合法流转：(来源状态, 动作) -> 目标状态
LEGAL_TRANSITIONS: Dict[Tuple[TaskStatus, TransitionAction], TaskStatus] = {
    (TaskStatus.TODO, TransitionAction.START): TaskStatus.IN_PROGRESS,
    (TaskStatus.TODO, TransitionAction.SKIP): TaskStatus.SKIPPED,
    (TaskStatus.TODO, TransitionAction.BLOCK): TaskStatus.BLOCKED,
    (TaskStatus.IN_PROGRESS, TransitionAction.COMPLETE): TaskStatus.DONE,
    (TaskStatus.IN_PROGRESS, TransitionAction.SKIP): TaskStatus.SKIPPED,
    (TaskStatus.IN_PROGRESS, TransitionAction.BLOCK): TaskStatus.BLOCKED,
    (TaskStatus.BLOCKED, TransitionAction.UNBLOCK): TaskStatus.IN_PROGRESS,
    (TaskStatus.DONE, TransitionAction.REOPEN): TaskStatus.TODO,
    (TaskStatus.SKIPPED, TransitionAction.REOPEN): TaskStatus.TODO,
}

#: 仅主管可执行的动作
SUPERVISOR_ONLY_ACTIONS: FrozenSet[TransitionAction] = frozenset({TransitionAction.REOPEN})


def legal_targets(status: TaskStatus) -> FrozenSet[TaskStatus]:
    """给定状态下所有可达的目标状态（用于矩阵测试）。"""

    return frozenset(
        target for (src, _action), target in LEGAL_TRANSITIONS.items() if src is status
    )


def is_legal(status: TaskStatus, action: TransitionAction) -> bool:
    """判断流转是否合法。"""

    return (status, action) in LEGAL_TRANSITIONS


def target_of(status: TaskStatus, action: TransitionAction) -> TaskStatus:
    """返回目标状态；非法流转抛 IllegalTransitionError。"""

    from app.sop.errors import IllegalTransitionError

    key = (status, action)
    if key not in LEGAL_TRANSITIONS:
        raise IllegalTransitionError(
            f"当前状态 {status.value} 不允许动作 {action.value}",
            detail={
                "from_status": status.value,
                "action": action.value,
                "allowed_actions": sorted(
                    a.value for (s, a) in LEGAL_TRANSITIONS if s is status
                ),
            },
        )
    return LEGAL_TRANSITIONS[key]


def action_allowed_for(status: TaskStatus, action: TransitionAction, is_supervisor: bool) -> bool:
    """权限与状态的合成判定：非主管不得执行主管专属动作。"""

    if action in SUPERVISOR_ONLY_ACTIONS and not is_supervisor:
        return False
    return is_legal(status, action)


def full_transition_matrix() -> Dict[str, Dict[str, str]]:
    """导出 状态 × 动作 全矩阵：合法给目标状态，非法给 "illegal"。"""

    matrix: Dict[str, Dict[str, str]] = {}
    for status in TaskStatus:
        row: Dict[str, str] = {}
        for action in TransitionAction:
            row[action.value] = (
                LEGAL_TRANSITIONS[(status, action)].value
                if (status, action) in LEGAL_TRANSITIONS
                else "illegal"
            )
        matrix[status.value] = row
    return matrix