"""FastAPI 依赖：会话、操作人身份、Redis 缓存。"""

from __future__ import annotations

from typing import Iterator, Optional

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.config import load_settings
from app.db.session import get_session_factory

HEADER_ACTOR_ID = "X-Actor-Id"
HEADER_ORG_ID = "X-Org-Id"


def get_db() -> Iterator[Session]:
    """请求级数据库会话。"""

    factory = get_session_factory(load_settings(require_database=False))
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_actor_id(x_actor_id: Optional[str] = Header(default=None, alias=HEADER_ACTOR_ID)) -> str:
    """操作人标识：来自请求头（真实部署由网关 / IAM 注入）。"""

    if not x_actor_id or not x_actor_id.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "missing_actor", "message": f"缺少 {HEADER_ACTOR_ID} 请求头"},
        )
    return x_actor_id.strip()


def get_org_id(x_org_id: Optional[str] = Header(default=None, alias=HEADER_ORG_ID)) -> Optional[str]:
    """组织标识（可选）。"""

    return x_org_id.strip() if x_org_id and x_org_id.strip() else None