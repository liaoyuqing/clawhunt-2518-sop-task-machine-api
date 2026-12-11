"""PG 专项：确认跑在真实 PostgreSQL 16 + pgvector 上。"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

COLUMNS_SQL = (
    'SELECT column_name, data_type FROM information_schema.columns '
    'WHERE table_name = :t ORDER BY ordinal_position'
)


@pytest.mark.pg
def test_server_is_postgres_16(db_session: Session) -> None:
    '''服务端版本必须是 PostgreSQL 16。'''

    version = db_session.execute(text('SHOW server_version')).scalar()
    assert version.startswith('16.'), version


@pytest.mark.pg
def test_pgvector_extension_present(db_session: Session) -> None:
    '''pgvector 扩展已启用。'''

    rows = db_session.execute(
        text('SELECT extname, extversion FROM pg_extension WHERE extname = :name'),
        {'name': 'vector'},
    ).all()
    assert rows, 'pgvector 扩展缺失'


@pytest.mark.pg
def test_sop_task_event_table_columns(db_session: Session) -> None:
    '''sop_task_event 表结构含统一审计列。'''

    rows = db_session.execute(text(COLUMNS_SQL), {'t': 'sop_task_event'}).all()
    names = {r[0] for r in rows}
    for expected in (
        'id',
        'org_id',
        'site_id',
        'created_at',
        'created_by',
        'updated_at',
        'deleted_at',
        'task_id',
        'action',
        'from_status',
        'to_status',
        'actor_id',
        'reason',
        'occurred_at',
    ):
        assert expected in names, expected


@pytest.mark.pg
def test_uuid_columns_are_native_uuid(db_session: Session) -> None:
    '''主键与 org_id / site_id 是原生 UUID 类型。'''

    rows = db_session.execute(
        text(
            'SELECT column_name, data_type FROM information_schema.columns '
            'WHERE table_name = :t AND data_type = :dtype ORDER BY column_name'
        ),
        {'t': 'sop_task', 'dtype': 'uuid'},
    ).all()
    names = {r[0] for r in rows}
    for expected in ('id', 'org_id', 'site_id'):
        assert expected in names, expected


@pytest.mark.pg
def test_jsonb_columns(db_session: Session) -> None:
    '''检查项 / 输出等半结构化列使用 JSONB。'''

    rows = db_session.execute(
        text(
            'SELECT column_name, data_type FROM information_schema.columns '
            'WHERE table_name = :t AND data_type = :dtype ORDER BY column_name'
        ),
        {'t': 'sop_task', 'dtype': 'jsonb'},
    ).all()
    names = {r[0] for r in rows}
    for expected in ('required_checklist', 'output_form', 'output'):
        assert expected in names, expected