"""pytest 夹具：真实 PostgreSQL 16 库 + 虚构测试数据。"""

from __future__ import annotations

import os
import time
import uuid
from typing import Any, Dict, Iterator, List, Optional
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.api.app import create_app
from app.db.base import Base
from app.db.models import (
    AuditLog,
    SopIdentityNonce,
    SopStepTemplate,
    SopTask,
    SopTaskDependency,
    SopTaskEvent,
)
from app.identity import sign

TEST_DSN_ENV = "SOP_TEST_DSN"
TEST_SECRET_ENV = "SOP_IDENTITY_HMAC_SECRET"
TEST_IDENTITY_SECRET = "unit-test-identity-secret"

ORG_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
SITE_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")
EXECUTOR = "user-executor-001"
DELEGATE = "user-delegate-002"
SUPERVISOR = "user-supervisor-003"
OUTSIDER = "user-outsider-004"

ALL_TABLES = (
    AuditLog,
    SopIdentityNonce,
    SopStepTemplate,
    SopTaskDependency,
    SopTaskEvent,
    SopTask,
)


def _dsn() -> Optional[str]:
    """测试库连接串；只从环境变量读取。"""

    return (os.environ.get(TEST_DSN_ENV) or "").strip() or None

def _drop_all(engine: Any) -> None:
    """清空本单涉及的表（测试库专用）。"""

    with engine.begin() as conn:
        conn.execute(
            text(
                "DROP TABLE IF EXISTS sop_task_event, sop_task_dependency, "
                "sop_task, sop_step_template, audit_log, sop_identity_nonces CASCADE"
            )
        )


@pytest.fixture(scope="session")
def pg_engine() -> Iterator[Any]:
    """会话级引擎：连真实 PostgreSQL 16，建表后整场复用。"""

    dsn = _dsn()
    if not dsn:
        pytest.skip(f"未设置 {TEST_DSN_ENV}，跳过需要真实 PostgreSQL 16 的用例")
    engine = create_engine(dsn, pool_pre_ping=True, future=True)
    _drop_all(engine)
    Base.metadata.create_all(engine)
    yield engine
    _drop_all(engine)
    engine.dispose()


@pytest.fixture()
def db_session(pg_engine: Any) -> Iterator[Session]:
    """用例级会话：每个用例前后清表，保证互不干扰。"""

    _drop_all(pg_engine)
    Base.metadata.create_all(pg_engine)
    factory = sessionmaker(bind=pg_engine, autoflush=False, expire_on_commit=False, future=True)
    session = factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def sign_headers(
    *,
    method: str,
    path: str,
    actor_id: str,
    secret: str = TEST_IDENTITY_SECRET,
    timestamp: Optional[str] = None,
    nonce: Optional[str] = None,
    signature: Optional[str] = None,
) -> Dict[str, str]:
    """构造一套身份断言头（测试侧签名，等价于平台网关行为）。"""

    ts = timestamp if timestamp is not None else str(int(time.time()))
    nc = nonce if nonce is not None else uuid.uuid4().hex
    sig = signature
    if sig is None:
        sig = sign(secret, method=method, path=path, actor_id=actor_id, timestamp=ts, nonce=nc)
    return {
        "X-Actor-Id": actor_id,
        "X-Identity-Timestamp": ts,
        "X-Identity-Nonce": nc,
        "X-Identity-Signature": sig,
    }


class SignedTestClient(TestClient):
    """测试客户端：带 X-Actor-Id 时自动补签，保持既有调用写法不变。"""

    def __init__(self, app: Any, *, secret: str = TEST_IDENTITY_SECRET, **kwargs: Any) -> None:
        super().__init__(app, **kwargs)
        self._secret = secret

    def request(self, method: str, url: str, **kwargs: Any) -> Any:
        headers = dict(kwargs.pop("headers", None) or {})
        actor = headers.get("X-Actor-Id")
        if actor and "X-Identity-Signature" not in headers:
            ts = str(int(time.time()))
            nonce = uuid.uuid4().hex
            path = urlsplit(url).path
            headers["X-Identity-Timestamp"] = ts
            headers["X-Identity-Nonce"] = nonce
            headers["X-Identity-Signature"] = sign(
                self._secret,
                method=method,
                path=path,
                actor_id=actor,
                timestamp=ts,
                nonce=nonce,
            )
        kwargs["headers"] = headers
        return super().request(method, url, **kwargs)


@pytest.fixture()
def client(pg_engine: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """FastAPI 测试客户端：注入测试库连接串与身份签名密钥（自动补签）。"""

    dsn = _dsn()
    monkeypatch.setenv("SOP_DATABASE_URL", dsn)
    monkeypatch.setenv("SOP_TEST_DSN", dsn)
    monkeypatch.setenv(TEST_SECRET_ENV, TEST_IDENTITY_SECRET)
    from app.db import session as session_module

    session_module.reset_engine()
    with SignedTestClient(create_app()) as test_client:
        yield test_client
    session_module.reset_engine()


@pytest.fixture()
def raw_client(pg_engine: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """不做任何补签的客户端：用于验证伪造 / 篡改 / 重放会被拒。"""

    dsn = _dsn()
    monkeypatch.setenv("SOP_DATABASE_URL", dsn)
    monkeypatch.setenv("SOP_TEST_DSN", dsn)
    monkeypatch.setenv(TEST_SECRET_ENV, TEST_IDENTITY_SECRET)
    from app.db import session as session_module

    session_module.reset_engine()
    with TestClient(create_app()) as test_client:
        yield test_client
    session_module.reset_engine()

@pytest.fixture()
def make_task(db_session: Session) -> Any:
    """创建虚构测试任务。"""

    from app.sop.enums import TaskStatus

    counter = {"n": 0}

    def _factory(
        *,
        status: str = TaskStatus.TODO.value,
        skippable: bool = True,
        required_checklist: Optional[List[Dict[str, Any]]] = None,
        output_form: Optional[Dict[str, Any]] = None,
        assignee_id: str = EXECUTOR,
        delegate_id: Optional[str] = DELEGATE,
        supervisor_id: Optional[str] = SUPERVISOR,
        title: str = "测试步骤",
    ) -> SopTask:
        counter["n"] += 1
        checklist = (
            required_checklist
            if required_checklist is not None
            else [{"name": "check-a", "required": True}]
        )
        task = SopTask(
            org_id=ORG_ID,
            site_id=SITE_ID,
            step_code=f"STEP-{counter['n']:04d}",
            title=title,
            description="虚构测试数据",
            status=status,
            assignee_id=assignee_id,
            delegate_id=delegate_id,
            supervisor_id=supervisor_id,
            skippable=skippable,
            required_checklist=list(checklist),
            output_form=dict(output_form or {}),
            created_by=EXECUTOR,
        )
        db_session.add(task)
        db_session.commit()
        return task

    return _factory


@pytest.fixture()
def make_dependency(db_session: Session) -> Any:
    """登记依赖步骤：前置完成后生成后继待办。"""

    def _factory(prerequisite_task_id: uuid.UUID, **kwargs: Any) -> SopTaskDependency:
        dep = SopTaskDependency(
            org_id=ORG_ID,
            site_id=SITE_ID,
            prerequisite_task_id=prerequisite_task_id,
            status="waiting",
            dependent_step_code=kwargs.get("dependent_step_code", "STEP-NEXT"),
            dependent_title=kwargs.get("dependent_title", "后继步骤"),
            dependent_description="虚构测试数据",
            dependent_assignee_id=kwargs.get("dependent_assignee_id", EXECUTOR),
            dependent_delegate_id=kwargs.get("dependent_delegate_id", DELEGATE),
            dependent_supervisor_id=kwargs.get("dependent_supervisor_id", SUPERVISOR),
            dependent_skippable=kwargs.get("dependent_skippable", True),
            dependent_required_checklist=kwargs.get("dependent_required_checklist", []),
            dependent_output_form=kwargs.get("dependent_output_form", {}),
            created_by=EXECUTOR,
        )
        db_session.add(dep)
        db_session.commit()
        return dep

    return _factory