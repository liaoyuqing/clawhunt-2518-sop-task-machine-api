"""声明式基类与公共列。"""

from __future__ import annotations

from datetime import datetime
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """所有业务表的声明式基类。"""


class UUIDPrimaryKeyMixin:
    """主键统一为 UUID。"""

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)


class AuditColumnsMixin:
    """统一审计列：创建人 / 创建时间 / 更新时间 / 软删除时间。"""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)