"""调用方身份断言：服务端校验签名来源，不采信客户端单头自称（返修轮 2）。

设计要点：
1. 平台网关按登录会话签发 X-Actor-Id，并用共享密钥对该断言做 HMAC-SHA256 签名；
2. 服务端用 HMAC 断言校验「这组头确实由持密钥方签发、且未被篡改」；
3. 时间戳 ±300 秒容差，nonce 落库唯一索引防重放；
4. 密钥只从环境变量 SOP_IDENTITY_HMAC_SECRET 读取，未配置时 fail closed（503）。
"""

from __future__ import annotations

import hashlib
import hmac
from typing import Optional

from app.sop.errors import SopError

HEADER_ACTOR_ID = "X-Actor-Id"
HEADER_TIMESTAMP = "X-Identity-Timestamp"
HEADER_NONCE = "X-Identity-Nonce"
HEADER_SIGNATURE = "X-Identity-Signature"

DEFAULT_TOLERANCE_SECONDS = 300


class IdentityAssertionMissing(SopError):
    """缺少任一身份断言头。"""

    status_code = 401
    code = "identity_assertion_missing"


class SignatureInvalid(SopError):
    """签名与断言内容不匹配（伪造 / 篡改 / 密钥不符）。"""

    status_code = 401
    code = "signature_invalid"


class TimestampExpired(SopError):
    """时间戳超出容差窗口。"""

    status_code = 401
    code = "timestamp_expired"


class NonceReplayed(SopError):
    """同一 nonce 被重复使用。"""

    status_code = 401
    code = "nonce_replayed"


class IdentitySecretMissing(SopError):
    """未配置签名密钥：fail closed，绝不静默降级为「信任客户端」。"""

    status_code = 503
    code = "identity_secret_missing"


def canonical_message(
    method: str, path: str, actor_id: str, timestamp: str, nonce: str
) -> str:
    """待签名原文：方法、路径、操作人、时间戳、nonce 逐行拼接。"""

    return "\n".join([method.upper(), path, actor_id, str(timestamp), str(nonce)])


def sign(
    secret: str,
    *,
    method: str,
    path: str,
    actor_id: str,
    timestamp: str,
    nonce: str,
) -> str:
    """计算小写 hex 签名（网关侧与测试侧共用）。"""

    message = canonical_message(method, path, actor_id, timestamp, nonce)
    digest = hmac.new(
        secret.encode("utf-8"), message.encode("utf-8"), hashlib.sha256
    )
    return digest.hexdigest()


def verify_signature(
    secret: str,
    *,
    method: str,
    path: str,
    actor_id: str,
    timestamp: str,
    nonce: str,
    signature: str,
) -> bool:
    """常量时间比对签名。"""

    expected = sign(
        secret,
        method=method,
        path=path,
        actor_id=actor_id,
        timestamp=timestamp,
        nonce=nonce,
    )
    return hmac.compare_digest(expected, (signature or "").strip().lower())


def check_timestamp(
    timestamp: str, *, now: Optional[float] = None, tolerance: int = DEFAULT_TOLERANCE_SECONDS
) -> None:
    """时间戳必须在 ±tolerance 秒内且可解析为整数秒。"""

    import time

    raw = (timestamp or "").strip()
    if not raw:
        raise IdentityAssertionMissing("缺少身份时间戳", detail={"header": HEADER_TIMESTAMP})
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise TimestampExpired(
            "身份时间戳不是整数秒", detail={"header": HEADER_TIMESTAMP}
        ) from exc
    current = time.time() if now is None else now
    if abs(current - value) > tolerance:
        raise TimestampExpired(
            "身份时间戳超出允许窗口",
            detail={
                "header": HEADER_TIMESTAMP,
                "tolerance_seconds": tolerance,
                "now": int(current),
            },
        )

