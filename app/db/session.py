"""数据库会话管理。"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator, Optional

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, load_settings

_engine: Optional[Engine] = None
_session_factory: Optional[sessionmaker] = None


def get_engine(settings: Optional[Settings] = None) -> Engine:
    settings = settings or load_settings()
    global _engine
    if _engine is None:
        _engine = create_engine(
            settings.database_url,
            pool_pre_ping=True,
            future=True,
        )
    return _engine


def get_session_factory(settings: Optional[Settings] = None) -> sessionmaker:
    settings = settings or load_settings()
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=get_engine(settings), autoflush=False, expire_on_commit=False, future=True
        )
    return _session_factory


def reset_engine() -> None:
    """测试隔离用：丢弃缓存的 engine / session factory。"""

    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


@contextmanager
def session_scope(settings: Optional[Settings] = None) -> Iterator[Session]:
    """事务边界：正常提交，异常回滚。"""

    factory = get_session_factory(settings)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()