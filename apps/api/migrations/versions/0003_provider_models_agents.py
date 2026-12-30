"""Add provider model catalogs, provider validation state, and bounded agent tasks."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_provider_models_agents"
down_revision: Union[str, None] = "0002_tenants_providers"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("provider_configs", sa.Column("connection_status", sa.String(length=16), server_default="untested", nullable=False))
    op.add_column("provider_configs", sa.Column("last_validated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("provider_configs", sa.Column("last_error", sa.String(length=500), nullable=True))
    op.add_column("provider_configs", sa.Column("fallback_provider", sa.String(length=32), nullable=True))
    op.add_column("provider_configs", sa.Column("model_catalog_updated_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        "ck_provider_configs_connection_status",
        "provider_configs",
        "connection_status IN ('untested', 'connected', 'failed', 'disabled')",
    )
    op.create_check_constraint(
        "ck_provider_configs_fallback_provider",
        "provider_configs",
        "fallback_provider IS NULL OR fallback_provider IN ('anthropic', 'gemini', 'openai', 'groq', 'openrouter', 'mistral')",
    )

    op.create_table(
        "ai_models",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("model_id", sa.String(length=200), nullable=False),
        sa.Column("display_name", sa.String(length=200), nullable=True),
        sa.Column("context_window", sa.Integer(), nullable=True),
        sa.Column("input_modalities", sa.Text(), nullable=True),
        sa.Column("supports_tools", sa.Boolean(), nullable=True),
        sa.Column("supports_structured_output", sa.Boolean(), nullable=True),
        sa.Column("discovered_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("organization_id", "provider", "model_id", name="uq_ai_models_org_provider_model"),
    )
    op.create_index("ix_ai_models_organization_id", "ai_models", ["organization_id"])

    op.create_table(
        "agents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=500), server_default="", nullable=False),
        sa.Column("department", sa.String(length=80), nullable=False),
        sa.Column("role", sa.String(length=80), nullable=False),
        sa.Column("system_instructions", sa.Text(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=True),
        sa.Column("model_id", sa.String(length=200), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="Idle", nullable=False),
        sa.Column("max_execution_seconds", sa.Integer(), server_default="120", nullable=False),
        sa.Column("max_tokens", sa.Integer(), server_default="4096", nullable=False),
        sa.Column("max_concurrency", sa.Integer(), server_default="1", nullable=False),
        sa.Column("max_spend_usd", sa.Float(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.CheckConstraint(
            "status IN ('Idle', 'Planning', 'Thinking', 'Working', 'Waiting', 'Completed', 'Failed', 'Paused')",
            name="ck_agents_status",
        ),
    )
    op.create_index("ix_agents_organization_id", "agents", ["organization_id"])

    op.create_table(
        "agent_tasks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("agent_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="Queued", nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=True),
        sa.Column("model_id", sa.String(length=200), nullable=True),
        sa.Column("result_text", sa.Text(), nullable=True),
        sa.Column("error_type", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.CheckConstraint(
            "status IN ('Queued', 'Planning', 'Thinking', 'Working', 'Waiting', 'Completed', 'Failed', 'Paused')",
            name="ck_agent_tasks_status",
        ),
    )
    op.create_index("ix_agent_tasks_organization_id", "agent_tasks", ["organization_id"])
    op.create_index("ix_agent_tasks_agent_id", "agent_tasks", ["agent_id"])


def downgrade() -> None:
    op.drop_index("ix_agent_tasks_agent_id", table_name="agent_tasks")
    op.drop_index("ix_agent_tasks_organization_id", table_name="agent_tasks")
    op.drop_table("agent_tasks")
    op.drop_index("ix_agents_organization_id", table_name="agents")
    op.drop_table("agents")
    op.drop_index("ix_ai_models_organization_id", table_name="ai_models")
    op.drop_table("ai_models")
    op.drop_constraint("ck_provider_configs_fallback_provider", "provider_configs", type_="check")
    op.drop_constraint("ck_provider_configs_connection_status", "provider_configs", type_="check")
    op.drop_column("provider_configs", "model_catalog_updated_at")
    op.drop_column("provider_configs", "fallback_provider")
    op.drop_column("provider_configs", "last_error")
    op.drop_column("provider_configs", "last_validated_at")
    op.drop_column("provider_configs", "connection_status")
