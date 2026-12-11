"""SOP 待办状态机与事件表

Revision ID: 0001_sop_task_state_machine
Revises:
Create Date: 2026-12-11
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_sop_task_state_machine"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """建表：sop_task / sop_task_event / sop_task_dependency / sop_step_template / audit_log。"""

    # pgvector 扩展：技术栈约定为 PostgreSQL 16 + pgvector（幂等安装）
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "sop_task",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("step_code", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("assignee_id", sa.String(length=64), nullable=False),
        sa.Column("delegate_id", sa.String(length=64), nullable=True),
        sa.Column("supervisor_id", sa.String(length=64), nullable=True),
        sa.Column("skippable", sa.Boolean(), nullable=False),
        sa.Column("required_checklist", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("output_form", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("output", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("checklist_state", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("blocked_reason", sa.Text(), nullable=True),
        sa.Column("expected_unblock_date", sa.Date(), nullable=True),
        sa.Column("skipped_reason", sa.Text(), nullable=True),
        sa.Column("depends_on_task_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["depends_on_task_id"], ["sop_task.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sop_task_org_id", "sop_task", ["org_id"])
    op.create_index("ix_sop_task_site_id", "sop_task", ["site_id"])
    op.create_index("ix_sop_task_status", "sop_task", ["status"])
    op.create_index("ix_sop_task_org_status", "sop_task", ["org_id", "status"])
    op.create_table(
        "sop_task_event",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("from_status", sa.String(length=32), nullable=False),
        sa.Column("to_status", sa.String(length=32), nullable=False),
        sa.Column("actor_id", sa.String(length=64), nullable=False),
        sa.Column("actor_role", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("output", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("checklist_state", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["task_id"], ["sop_task.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sop_task_event_task_id", "sop_task_event", ["task_id"])
    op.create_index("ix_sop_task_event_org_id", "sop_task_event", ["org_id"])
    op.create_index("ix_sop_task_event_site_id", "sop_task_event", ["site_id"])
    op.create_index(
        "ix_sop_task_event_task_occurred",
        "sop_task_event",
        ["task_id", "occurred_at"],
    )
    op.create_table(
        "sop_task_dependency",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("prerequisite_task_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("dependent_step_code", sa.String(length=64), nullable=False),
        sa.Column("dependent_title", sa.String(length=255), nullable=False),
        sa.Column("dependent_description", sa.Text(), nullable=True),
        sa.Column("dependent_assignee_id", sa.String(length=64), nullable=False),
        sa.Column("dependent_delegate_id", sa.String(length=64), nullable=True),
        sa.Column("dependent_supervisor_id", sa.String(length=64), nullable=True),
        sa.Column("dependent_skippable", sa.Boolean(), nullable=False),
        sa.Column(
            "dependent_required_checklist",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "dependent_output_form",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("generated_task_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["generated_task_id"], ["sop_task.id"]),
        sa.ForeignKeyConstraint(["prerequisite_task_id"], ["sop_task.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_sop_task_dependency_prerequisite_task_id",
        "sop_task_dependency",
        ["prerequisite_task_id"],
    )
    op.create_index("ix_sop_task_dependency_org_id", "sop_task_dependency", ["org_id"])
    op.create_index("ix_sop_task_dependency_site_id", "sop_task_dependency", ["site_id"])
    op.create_table(
        "sop_step_template",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("step_code", sa.String(length=64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("skippable", sa.Boolean(), nullable=False),
        sa.Column("required_checklist", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("output_form", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "org_id",
            "site_id",
            "step_code",
            "version",
            name="uq_sop_step_template",
        ),
    )
    op.create_index("ix_sop_step_template_org_id", "sop_step_template", ["org_id"])
    op.create_index("ix_sop_step_template_site_id", "sop_step_template", ["site_id"])
    op.create_table(
        "audit_log",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("actor_id", sa.String(length=64), nullable=False),
        sa.Column("subject_type", sa.String(length=64), nullable=False),
        sa.Column("subject_id", sa.String(length=64), nullable=False),
        sa.Column("before_state", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("after_state", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_log_org_id", "audit_log", ["org_id"])
    op.create_index("ix_audit_log_site_id", "audit_log", ["site_id"])
    op.create_index("ix_audit_log_action", "audit_log", ["action"])


def downgrade() -> None:
    """按依赖反序删表。"""

    op.execute("DROP TABLE IF EXISTS audit_log")
    op.execute("DROP TABLE IF EXISTS sop_step_template")
    op.execute("DROP TABLE IF EXISTS sop_task_dependency")
    op.execute("DROP TABLE IF EXISTS sop_task_event")
    op.execute("DROP TABLE IF EXISTS sop_task")