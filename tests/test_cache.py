"""Redis 缓存层测试（无 Redis 时自动跳过）。"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.db.models import SopStepTemplate
from app.sop.cache import CACHE_PREFIX, StepTemplateCache, build_redis_client
from tests.conftest import ORG_ID, SITE_ID


@pytest.fixture()
def redis_client() -> Any:
    client = build_redis_client()
    if client is None:
        pytest.skip('未配置可用的 SOP_REDIS_URL，跳过 Redis 用例')
    yield client
    for key in client.scan_iter(match=CACHE_PREFIX + '*'):
        client.delete(key)


@pytest.mark.pg
def test_cache_miss_falls_back_to_db(
    db_session: Session, redis_client: Any
) -> None:
    '''未命中缓存时从数据库读，并回填 Redis。'''

    step_code = 'STEP-CACHE-01'
    db_session.add(
        SopStepTemplate(
            org_id=ORG_ID,
            site_id=SITE_ID,
            step_code=step_code,
            version=1,
            title='缓存测试步骤',
            skippable=True,
            required_checklist=[{'name': 'check-a', 'required': True}],
            output_form={'fields': []},
            created_by='user-executor-001',
        )
    )
    db_session.commit()
    redis_client.delete(CACHE_PREFIX + f'{ORG_ID}:{SITE_ID}:{step_code}')
    cache = StepTemplateCache(db_session, redis_client)
    payload = cache.get(str(ORG_ID), str(SITE_ID), step_code)
    assert payload is not None
    assert payload['title'] == '缓存测试步骤'
    key = CACHE_PREFIX + f'{ORG_ID}:{SITE_ID}:{step_code}'
    assert redis_client.exists(key)


@pytest.mark.pg
def test_cache_hit_avoids_db(
    db_session: Session, redis_client: Any
) -> None:
    '''命中缓存时直接返回，不查数据库。'''

    step_code = 'STEP-CACHE-02'
    key = CACHE_PREFIX + f'{ORG_ID}:{SITE_ID}:{step_code}'
    redis_client.set(key, '{"step_code": "STEP-CACHE-02", "title": "来自缓存"}')
    cache = StepTemplateCache(db_session, redis_client)
    payload = cache.get(str(ORG_ID), str(SITE_ID), step_code)
    assert payload['title'] == '来自缓存'


@pytest.mark.pg
def test_cache_works_without_redis(
    db_session: Session
) -> None:
    '''Redis 不可用时降级为直连数据库，不阻断主流程。'''

    step_code = 'STEP-CACHE-03'
    db_session.add(
        SopStepTemplate(
            org_id=ORG_ID,
            site_id=SITE_ID,
            step_code=step_code,
            version=1,
            title='降级测试步骤',
            skippable=False,
            required_checklist=[],
            output_form={},
            created_by='user-executor-001',
        )
    )
    db_session.commit()
    cache = StepTemplateCache(db_session, None)
    payload = cache.get(str(ORG_ID), str(SITE_ID), step_code)
    assert payload['title'] == '降级测试步骤'