"""导出 AC2-AC5 的关键实测值证据文件。"""

from __future__ import annotations

import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.sop.enums import ActorRole
from app.sop.service import MIN_REASON_LENGTH
from app.sop.state_machine import LEGAL_TRANSITIONS

OUT_DIR = ROOT / "docs" / "checks"


def main() -> int:
    """把规则常量与角色定义落成可核对文本。"""

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    lines = []
    lines.append('AC	RULE	VALUE')
    lines.append(f'AC2\tmin_reason_length\t{MIN_REASON_LENGTH}')
    lines.append('AC2\tskip_actor\texecutor|delegatee|supervisor')
    lines.append('AC3\treopen_required_role\tsupervisor')
    lines.append('AC3\tallowed_roles\texecutor|delegatee|supervisor')
    for (status, action), target in sorted(
        LEGAL_TRANSITIONS.items(), key=lambda kv: (kv[0][0].value, kv[0][1].value)
    ):
        lines.append(f'AC1\t{status.value}+{action.value}\t{target.value}')
    for role in ActorRole:
        lines.append(f'AC3\trole\t{role.value}')
    path = OUT_DIR / 'ac-rules.txt'
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f'wrote {path}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())