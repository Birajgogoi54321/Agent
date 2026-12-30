"""Add structured memory and bounded orchestrator records."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_memory_orchestration"
down_revision: Union[str, None] = "0003_provider_models_agents"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("agents", sa.Column("template", sa.String(length=80), nullable=True))
    op.add_column("agents", sa.Column("allowed_tools", sa.Text(), server_default="[]", nullable=False))
    op.add_column("agents", sa.Column("permission_profile", sa.Text(), server_default="read_only", nullable=False))
    op.add_column("agents", sa.Column("memory_enabled", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("agents", sa.Column("max_depth", sa.Integer(), server_default="1", nullable=False))

    op.create_table(
        "agent_memory",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("agent_id", sa.Integer(), nullable=True),
        sa.Column("category", sa.String(length=16), nullable=False),
        sa.Column("scope_id", sa.String(length=128), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("source", sa.String(length=500), nullable=True),
        sa.Column("confidence", sa.Float(), server_default="0.5", nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "category IN ('user', 'website', 'agent', 'project', 'research', 'task')",
            name="ck_agent_memory_category",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_agent_memory_organization_id", "agent_memory", ["organization_id"])
    op.create_index("ix_agent_memory_agent_id", "agent_memory", ["agent_id"])
    op.create_index("ix_agent_memory_scope_id", "agent_memory", ["scope_id"])
    op.create_index("ix_agent_memory_expires_at", "agent_memory", ["expires_at"])

    op.create_table(
        "orchestrator_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="Queued", nullable=False),
        sa.Column("max_depth", sa.Integer(), server_default="1", nullable=False),
        sa.Column("max_steps", sa.Integer(), server_default="8", nullable=False),
        sa.Column("max_concurrency", sa.Integer(), server_default="1", nullable=False),
        sa.Column("max_tokens", sa.Integer(), server_default="32768", nullable=False),
        sa.Column("max_spend_usd", sa.Float(), server_default="1", nullable=False),
        sa.Column("result_text", sa.Text(), nullable=True),
        sa.Column("error_type", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('Queued', 'Planning', 'Working', 'Waiting', 'Completed', 'Failed', 'Paused')",
            name="ck_orchestrator_runs_status",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_orchestrator_runs_organization_id", "orchestrator_runs", ["organization_id"])
    op.create_index("ix_orchestrator_runs_created_by_user_id", "orchestrator_runs", ["created_by_user_id"])

    op.create_table(
        "orchestrator_steps",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=False),
        sa.Column("agent_id", sa.Integer(), nullable=False),
        sa.Column("task_id", sa.Integer(), nullable=True),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("depth", sa.Integer(), server_default="0", nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("depends_on", sa.Text(), server_default="[]", nullable=False),
        sa.Column("status", sa.String(length=16), server_default="Queued", nullable=False),
        sa.Column("result_text", sa.Text(), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("retry_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('Queued', 'Planning', 'Thinking', 'Working', 'Waiting', 'Completed', 'Failed', 'Skipped')",
            name="ck_orchestrator_steps_status",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["orchestrator_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["task_id"], ["agent_tasks.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_orchestrator_steps_organization_id", "orchestrator_steps", ["organization_id"])
    op.create_index("ix_orchestrator_steps_run_id", "orchestrator_steps", ["run_id"])
    op.create_index("ix_orchestrator_steps_agent_id", "orchestrator_steps", ["agent_id"])
    op.create_index("ix_orchestrator_steps_task_id", "orchestrator_steps", ["task_id"])


def downgrade() -> None:
    op.drop_index("ix_orchestrator_steps_task_id", table_name="orchestrator_steps")
    op.drop_index("ix_orchestrator_steps_agent_id", table_name="orchestrator_steps")
    op.drop_index("ix_orchestrator_steps_run_id", table_name="orchestrator_steps")
    op.drop_index("ix_orchestrator_steps_organization_id", table_name="orchestrator_steps")
    op.drop_table("orchestrator_steps")
    op.drop_index("ix_orchestrator_runs_created_by_user_id", table_name="orchestrator_runs")
    op.drop_index("ix_orchestrator_runs_organization_id", table_name="orchestrator_runs")
    op.drop_table("orchestrator_runs")
    op.drop_index("ix_agent_memory_expires_at", table_name="agent_memory")
    op.drop_index("ix_agent_memory_scope_id", table_name="agent_memory")
    op.drop_index("ix_agent_memory_agent_id", table_name="agent_memory")
    op.drop_index("ix_agent_memory_organization_id", table_name="agent_memory")
    op.drop_table("agent_memory")
    op.drop_column("agents", "max_depth")
    op.drop_column("agents", "memory_enabled")
    op.drop_column("agents", "permission_profile")
    op.drop_column("agents", "allowed_tools")
    op.drop_column("agents", "template")
