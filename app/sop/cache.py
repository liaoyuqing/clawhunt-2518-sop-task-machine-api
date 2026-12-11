"""步骤模板缓存：Redis 可用时缓存，否则回落到数据库（降级不报错）。"""

from __future__ import annotations

import json
import logging
import os
from typing import Any, Dict, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import SopStepTemplate

logger = logging.getLogger(__name__)

ENV_REDIS_URL = "SOP_REDIS_URL"
CACHE_TTL_SECONDS = 300
CACHE_PREFIX = "sop:step-template:"


class StepTemplateCache:
    """按 (org_id, site_id, step_code) 缓存步骤模板定义。"""

    def __init__(self, session: Session, redis_client: Optional[Any] = None) -> None:
        self._session = session
        self._redis = redis_client

    @staticmethod
    def _key(org_id: str, site_id: str, step_code: str) -> str:
        return f"{CACHE_PREFIX}{org_id}:{site_id}:{step_code}"

    def get(self, org_id: str, site_id: str, step_code: str) -> Optional[Dict[str, Any]]:
        """先读缓存，未命中回落数据库并回填。"""

        key = self._key(org_id, site_id, step_code)
        if self._redis is not None:
            try:
                raw = self._redis.get(key)
            except Exception:  # pragma: no cover - Redis 故障降级
                logger.warning("Redis 读取失败，回落数据库: %s", key)
                raw = None
            if raw:
                try:
                    return json.loads(raw)
                except (TypeError, ValueError):  # pragma: no cover - 脏缓存
                    logger.warning("Redis 缓存内容非法，按未命中处理: %s", key)
        stmt = select(SopStepTemplate).where(
            SopStepTemplate.org_id == org_id,
            SopStepTemplate.site_id == site_id,
            SopStepTemplate.step_code == step_code,
        )
        template = self._session.scalars(stmt).first()
        if template is None:
            return None
        payload = {
            "step_code": template.step_code,
            "title": template.title,
            "skippable": template.skippable,
            "required_checklist": list(template.required_checklist or []),
            "output_form": dict(template.output_form or {}),
        }
        if self._redis is not None:
            try:
                self._redis.setex(key, CACHE_TTL_SECONDS, json.dumps(payload, ensure_ascii=False))
            except Exception:  # pragma: no cover - Redis 故障降级
                logger.warning("Redis 回填失败，忽略: %s", key)
        return payload


def build_redis_client(redis_url: Optional[str] = None) -> Optional[Any]:
    """按 SOP_REDIS_URL 建立 Redis 客户端；未配置或不可用时返回 None（不阻断主流程）。"""

    url = (redis_url or os.environ.get(ENV_REDIS_URL) or "").strip()
    if not url:
        return None
    try:
        import redis

        client = redis.Redis.from_url(url, decode_responses=True, socket_connect_timeout=3)
        client.ping()
        return client
    except Exception as exc:  # pragma: no cover - 环境无 Redis 时降级
        logger.warning("Redis 不可用，降级为直连数据库: %s", exc)
        return None