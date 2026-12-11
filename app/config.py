"""配置只从环境变量读取；仓库内不得出现任何真实口令。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional

ENV_DATABASE_URL = "SOP_DATABASE_URL"
ENV_REDIS_URL = "SOP_REDIS_URL"
ENV_AUDIT_MODE = "SOP_AUDIT_MODE"
ENV_AUDIT_BASE_URL = "SOP_AUDIT_BASE_URL"
ENV_OUTPUT_VALIDATOR_MODE = "SOP_OUTPUT_VALIDATOR_MODE"
ENV_OUTPUT_VALIDATOR_BASE_URL = "SOP_OUTPUT_VALIDATOR_BASE_URL"
ENV_IDENTITY_SECRET = "SOP_IDENTITY_HMAC_SECRET"
ENV_AUDIT_TIMEOUT = "SOP_AUDIT_TIMEOUT_SECONDS"
ENV_VALIDATOR_TIMEOUT = "SOP_VALIDATOR_TIMEOUT_SECONDS"
ENV_ALLOW_INSECURE_HTTP = "SOP_ALLOW_INSECURE_HTTP"

DEFAULT_REMOTE_TIMEOUT_SECONDS = 3.0


@dataclass(frozen=True)
class Settings:
    database_url: str
    redis_url: Optional[str]
    audit_mode: str
    audit_base_url: Optional[str]
    output_validator_mode: str
    output_validator_base_url: Optional[str]
    identity_hmac_secret: Optional[str] = None
    audit_timeout_seconds: float = DEFAULT_REMOTE_TIMEOUT_SECONDS
    validator_timeout_seconds: float = DEFAULT_REMOTE_TIMEOUT_SECONDS
    allow_insecure_http: bool = False


def _float_env(name: str, default: float) -> float:
    """读取正数秒级超时；非法值回落到默认值。"""

    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def _bool_env(name: str) -> bool:
    """只认 1/true/yes。"""

    return (os.environ.get(name) or "").strip().lower() in {"1", "true", "yes", "on"}


def load_settings(require_database: bool = True) -> Settings:
    database_url = (os.environ.get(ENV_DATABASE_URL) or "").strip()
    if require_database and not database_url:
        raise RuntimeError(
            f"缺少环境变量 {ENV_DATABASE_URL}：数据库连接串只允许从环境变量读取"
        )
    redis_url = (os.environ.get(ENV_REDIS_URL) or "").strip() or None
    audit_mode = (os.environ.get(ENV_AUDIT_MODE) or "db").strip().lower()
    audit_base_url = (os.environ.get(ENV_AUDIT_BASE_URL) or "").strip() or None
    validator_mode = (os.environ.get(ENV_OUTPUT_VALIDATOR_MODE) or "local").strip().lower()
    validator_base_url = (os.environ.get(ENV_OUTPUT_VALIDATOR_BASE_URL) or "").strip() or None
    return Settings(
        database_url=database_url,
        redis_url=redis_url,
        audit_mode=audit_mode,
        audit_base_url=audit_base_url,
        output_validator_mode=validator_mode,
        output_validator_base_url=validator_base_url,
        identity_hmac_secret=(os.environ.get(ENV_IDENTITY_SECRET) or "").strip() or None,
        audit_timeout_seconds=_float_env(ENV_AUDIT_TIMEOUT, DEFAULT_REMOTE_TIMEOUT_SECONDS),
        validator_timeout_seconds=_float_env(
            ENV_VALIDATOR_TIMEOUT, DEFAULT_REMOTE_TIMEOUT_SECONDS
        ),
        allow_insecure_http=_bool_env(ENV_ALLOW_INSECURE_HTTP),
    )
