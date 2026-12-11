"""SOP 任务状态与流转动作枚举。"""

from __future__ import annotations

from enum import Enum


class TaskStatus(str, Enum):
    """待办任务状态。"""

    TODO = "todo"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    SKIPPED = "skipped"
    BLOCKED = "blocked"


class TransitionAction(str, Enum):
    """流转动作，与 HTTP 端点一一对应。"""

    START = "start"
    COMPLETE = "complete"
    SKIP = "skip"
    BLOCK = "block"
    UNBLOCK = "unblock"
    REOPEN = "reopen"


class ActorRole(str, Enum):
    """操作人在任务上的角色。"""

    EXECUTOR = "executor"
    DELEGATE = "delegatee"
    SUPERVISOR = "supervisor"