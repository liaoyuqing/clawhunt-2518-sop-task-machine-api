"""身份断言 nonce 表

Revision ID: 0002_sop_identity_nonces
Revises: 0001_sop_task_state_machine
Create Date: 2026-12-11
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002_sop_identity_nonces"
down_revision: Union[str, None] = "0001_sop_task_state_machine"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """建 sop_identity_nonces：nonce 唯一索引，用于防重放。"""

    op.create_table(
        "sop_identity_nonces",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("nonce", sa.String(length=128), nullable=False),
        sa.Column("actor_id", sa.String(length=64), nullable=False),
        sa.Column(
            "seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("nonce", name="uq_sop_identity_nonces_nonce"),
    )
    op.create_index(
        "ix_sop_identity_nonces_nonce", "sop_identity_nonces", ["nonce"], unique=False
    )
    op.create_index(
        "ix_sop_identity_nonces_actor_id", "sop_identity_nonces", ["actor_id"], unique=False
    )


def downgrade() -> None:
    """回滚：删表与索引。"""

    op.execute("DROP TABLE IF EXISTS sop_identity_nonces CASCADE")
