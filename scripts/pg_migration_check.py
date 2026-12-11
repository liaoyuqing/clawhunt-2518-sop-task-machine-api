"""迁移往返检查：在真实 PostgreSQL 16 上 downgrade → upgrade 并核对表结构。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PYTHON = str(ROOT / ".venv" / "Scripts" / "python.exe")
if not Path(PYTHON).exists():
    PYTHON = sys.executable

TABLES = [
    'sop_task',
    'sop_task_event',
    'sop_task_dependency',
    'sop_step_template',
    'audit_log',
    'sop_identity_nonces',
]


def alembic(*args: str) -> int:
    """调用 alembic CLI。"""

    env = dict(os.environ)
    env['PYTHONUTF8'] = '1'
    proc = subprocess.run(
        [PYTHON, '-m', 'alembic', *args],
        cwd=str(ROOT),
        env=env,
        text=True,
        encoding='utf-8',
        errors='replace',
        capture_output=True,
    )
    sys.stdout.write(proc.stdout)
    sys.stdout.write(proc.stderr)
    return proc.returncode


def main() -> int:
    """主流程。"""

    if not os.environ.get('SOP_DATABASE_URL'):
        print('ERROR: 需要 SOP_DATABASE_URL 环境变量', file=sys.stderr)
        return 2
    print('== step 1: downgrade base ==')
    rc = alembic('downgrade', 'base')
    if rc != 0:
        print('FAIL: downgrade 失败')
        return rc
    print('== step 2: upgrade head ==')
    rc = alembic('upgrade', 'head')
    if rc != 0:
        print('FAIL: upgrade 失败')
        return rc
    from sqlalchemy import create_engine, text

    engine = create_engine(os.environ['SOP_DATABASE_URL'], future=True)
    with engine.connect() as conn:
        version = conn.execute(text('SHOW server_version')).scalar()
        ext = conn.execute(
            text('SELECT extversion FROM pg_extension WHERE extname = :n'),
            {'n': 'vector'},
        ).scalar()
        rows = conn.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = :s AND table_name = ANY(:t)"
            ),
            {'s': 'public', 't': TABLES},
        ).scalars().all()
        rev = conn.execute(text('SELECT version_num FROM alembic_version')).scalar()
        indexes = conn.execute(
            text(
                "SELECT indexname FROM pg_indexes "
                "WHERE schemaname = :s AND tablename = 'sop_identity_nonces' "
                "ORDER BY indexname"
            ),
            {'s': 'public'},
        ).scalars().all()
    print(f'PG: {version}')
    print(f'pgvector: {ext}')
    print(f'alembic head: {rev}')
    print(f'tables: {sorted(rows)}')
    print(f'sop_identity_nonces indexes: {sorted(indexes)}')
    missing = [t for t in TABLES if t not in set(rows)]
    if missing:
        print('FAIL: 缺表 ' + ', '.join(missing))
        return 1
    print('RESULT: PASS')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())