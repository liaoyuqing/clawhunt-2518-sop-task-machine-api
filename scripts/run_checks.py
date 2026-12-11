"""一键校验脚本：迁移往返 + 分套件测试 + 证据文件产出。

用法（Windows PowerShell）：
    $env:SOP_DATABASE_URL = "postgresql+psycopg://<user>:<password>@<host>:5432/<db>"
    $env:SOP_TEST_DSN = $env:SOP_DATABASE_URL
    python scripts/run_checks.py --pg
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKS = ROOT / "docs" / "checks"

PYTEST = str(ROOT / ".venv" / "Scripts" / "python.exe")
if not Path(PYTEST).exists():
    PYTEST = sys.executable

SUITES = [
    ("ac1", ["tests/test_ac1_illegal_transitions.py"]),
    ("ac2", ["tests/test_ac2_skip_reason.py"]),
    ("ac3", ["tests/test_ac3_permissions.py"]),
    ("ac4", ["tests/test_ac4_checklist.py"]),
    ("ac5", ["tests/test_ac5_events.py"]),
    ("suite-api", ["tests/test_api.py"]),
    ("suite-cache", ["tests/test_cache.py"]),
    ("ac4-isolation", ["tests/test_ac4_checklist_isolation.py"]),
    ("12-identity-assertion", [
        "tests/test_identity_assertion.py",
        "tests/test_ac1_illegal_transitions.py",
        "tests/test_ac2_skip_reason.py",
        "tests/test_ac3_permissions.py",
        "tests/test_ac4_checklist.py",
    ]),
    ("14-http-stub", ["tests/test_http_stubs.py"]),
    ("13-offline-state-machine", ["tests/test_state_machine_offline.py"]),
    ("15-all-suite", ["tests"]),
]


def run(cmd: list, log_path: Path, env: dict) -> int:
    """执行命令并把 stdout/stderr 写入日志文件。"""

    CHECKS.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        cmd,
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    header = (
        "# command: " + " ".join(cmd) + "\n"
        "# cwd: " + str(ROOT) + "\n"
        "# started_at: " + datetime.now(timezone.utc).isoformat() + "\n"
        "# exit_code: " + str(proc.returncode) + "\n"
        "#" + "-" * 68 + "\n"
    )
    log_path.write_text(header + proc.stdout, encoding="utf-8")
    return proc.returncode


def main() -> int:
    """主流程：迁移往返 → 分套件测试 → 汇总。"""

    parser = argparse.ArgumentParser()
    parser.add_argument('--pg', action='store_true', help='需要真实 PostgreSQL 16')
    parser.add_argument('--skip-migration', action='store_true', help='跳过迁移往返检查')
    args = parser.parse_args()

    env = dict(os.environ)
    env['PYTHONUTF8'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    results = {}
    overall = 0

    if args.pg and not env.get('SOP_DATABASE_URL'):
        print('ERROR: 需要 SOP_DATABASE_URL 环境变量', file=sys.stderr)
        return 2

    if not args.skip_migration:
        steps = [
            (['-m', 'alembic', 'downgrade', 'base'], 'migration-downgrade'),
            (['-m', 'alembic', 'upgrade', 'head'], 'migration-upgrade'),
        ]
        for extra, label in steps:
            code = run(
                [PYTEST] + extra,
                CHECKS / f'{label}.log',
                env,
            )
            results[label] = code
            overall = overall or code

    for name, paths in SUITES:
        suite_env = env
        if name.startswith('13-'):
            # 离线套件刻意在无任何 SOP_* 环境变量下运行
            suite_env = {k: v for k, v in env.items() if not k.startswith('SOP_')}
        code = run(
            [
                PYTEST,
                '-m',
                'pytest',
                *paths,
                '-o',
                'addopts=',
                '-p',
                'no:cacheprovider',
                '-q',
            ],
            CHECKS / f'{name}.log',
            suite_env,
        )
        results[name] = code
        overall = overall or code

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "python": sys.version.split()[0],
        "suites": results,
        "result": "PASS" if overall == 0 else "FAIL",
    }
    (CHECKS / 'summary.json').write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    for name, code in results.items():
        print(f'{name}: exit={code}')
    print('RESULT:', summary['result'])
    return overall


if __name__ == '__main__':
    raise SystemExit(main())