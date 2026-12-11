"""FastAPI 依赖：会话、身份断言、Redis 缓存。"""

from __future__ import annotations

import time
from typing import Iterator, Optional

from fastapi import Depends, Header, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import load_settings
from app.db.models import SopIdentityNonce
from app.db.session import get_session_factory
from app.identity import (
    HEADER_ACTOR_ID,
    HEADER_NONCE,
    HEADER_SIGNATURE,
    HEADER_TIMESTAMP,
    IdentityAssertionMissing,
    IdentitySecretMissing,
    NonceReplayed,
    SignatureInvalid,
    check_timestamp,
    verify_signature,
)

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


def _record_nonce(nonce: str, actor_id: str) -> None:
    """把 nonce 写入独立事务：唯一索引冲突即判定重放。"""

    factory = get_session_factory(load_settings(require_database=False))
    session = factory()
    try:
        session.add(SopIdentityNonce(nonce=nonce, actor_id=actor_id, created_by=actor_id))
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise NonceReplayed(
            "该 nonce 已被使用（重放请求被拒绝）",
            detail={"header": HEADER_NONCE},
        ) from exc
    finally:
        session.close()


def verify_identity(request: Request) -> str:
    """校验身份断言，返回可信的 actor_id；任何一步失败都不降级。"""

    settings = load_settings(require_database=False)
    secret = settings.identity_hmac_secret
    if not secret:
        raise IdentitySecretMissing(
            "未配置身份签名密钥，拒绝处理请求（fail closed）",
            detail={"env": "SOP_IDENTITY_HMAC_SECRET"},
        )
    headers = request.headers
    actor_id = (headers.get(HEADER_ACTOR_ID) or "").strip()
    timestamp = (headers.get(HEADER_TIMESTAMP) or "").strip()
    nonce = (headers.get(HEADER_NONCE) or "").strip()
    signature = (headers.get(HEADER_SIGNATURE) or "").strip()
    missing = [
        name
        for name, value in (
            (HEADER_ACTOR_ID, actor_id),
            (HEADER_TIMESTAMP, timestamp),
            (HEADER_NONCE, nonce),
            (HEADER_SIGNATURE, signature),
        )
        if not value
    ]
    if missing:
        raise IdentityAssertionMissing(
            "缺少身份断言头：调用者身份不得由客户端单头自称",
            detail={"missing_headers": missing},
        )
    check_timestamp(timestamp, now=time.time())
    if not verify_signature(
        secret,
        method=request.method,
        path=request.url.path,
        actor_id=actor_id,
        timestamp=timestamp,
        nonce=nonce,
        signature=signature,
    ):
        raise SignatureInvalid(
            "身份签名校验失败：断言被篡改或签名密钥不符",
            detail={"header": HEADER_SIGNATURE},
        )
    _record_nonce(nonce, actor_id)
    return actor_id


def get_actor_id(request: Request) -> str:
    """可信操作人标识：HMAC 断言校验通过后才返回。"""

    return verify_identity(request)


def get_org_id(
    x_org_id: Optional[str] = Header(default=None, alias=HEADER_ORG_ID),
) -> Optional[str]:
    """组织标识（可选，仍需与断言中的 actor 归属一致时由网关注入）。"""

    return x_org_id.strip() if x_org_id and x_org_id.strip() else None
