"""导出状态机 × 动作 全矩阵证据文件。"""

from __future__ import annotations

import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.sop.enums import TaskStatus, TransitionAction
from app.sop.state_machine import full_transition_matrix, LEGAL_TRANSITIONS

OUT = ROOT / "docs" / "checks" / "ac1-matrix.txt"


def main() -> int:
    """把矩阵写成固定字段的文本证据。"""

    matrix = full_transition_matrix()
    lines = []
    lines.append('AC	STATUS	ACTION	RESULT	EXPECTED_HTTP')
    legal = 0
    illegal = 0
    for status in TaskStatus:
        for action in TransitionAction:
            target = matrix[status.value][action.value]
            if target == 'illegal':
                lines.append(f'AC1\t{status.value}\t{action.value}\tillegal\t409')
                illegal += 1
            else:
                lines.append(f'AC1\t{status.value}\t{action.value}\t{target}\t200')
                legal += 1
    lines.append(f'TOTAL\tlegal={legal}\tillegal={illegal}\ttotal={legal + illegal}')
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f'wrote {OUT} legal={legal} illegal={illegal}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())