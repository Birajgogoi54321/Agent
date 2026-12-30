"""Add tenant-scoped WordPress connections and publication jobs."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0009_wordpress_publishing"
down_revision: Union[str, None] = "0008_image_studio"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "wordpress_connections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("website_id", sa.Integer(), nullable=False),
        sa.Column("base_url", sa.String(length=2048), nullable=False),
        sa.Column("username", sa.String(length=255), nullable=False),
        sa.Column("credential_ciphertext", sa.LargeBinary(), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("connection_status", sa.String(length=16), server_default="untested", nullable=False),
        sa.Column("last_error", sa.String(length=300), nullable=True),
        sa.Column("last_validated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "connection_status IN ('untested', 'connected', 'failed', 'disabled')",
            name="ck_wordpress_connections_status",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["website_id"], ["seo_websites.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("website_id", name="uq_wordpress_connections_website_id"),
    )
    op.create_index(
        "ix_wordpress_connections_organization_id",
        "wordpress_connections",
        ["organization_id"],
    )

    op.create_table(
        "wordpress_publishing_jobs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("website_id", sa.Integer(), nullable=False),
        sa.Column("article_id", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("celery_task_id", sa.String(length=255), nullable=False),
        sa.Column("idempotency_token", sa.String(length=64), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="Queued", nullable=False),
        sa.Column("wordpress_post_id", sa.Integer(), nullable=True),
        sa.Column("wordpress_post_url", sa.String(length=2048), nullable=True),
        sa.Column("error_type", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "mode IN ('draft', 'schedule')",
            name="ck_wordpress_publishing_jobs_mode",
        ),
        sa.CheckConstraint(
            "status IN ('Queued', 'Publishing', 'Drafted', 'Scheduled', 'Published', 'Failed')",
            name="ck_wordpress_publishing_jobs_status",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["website_id"], ["seo_websites.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["article_id"], ["content_articles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("article_id", name="uq_wordpress_publishing_jobs_article_id"),
        sa.UniqueConstraint("celery_task_id", name="uq_wordpress_publishing_jobs_celery_task_id"),
        sa.UniqueConstraint("idempotency_token", name="uq_wordpress_publishing_jobs_idempotency_token"),
    )
    for column in ("organization_id", "website_id", "created_by_user_id"):
        op.create_index(f"ix_wordpress_publishing_jobs_{column}", "wordpress_publishing_jobs", [column])


def downgrade() -> None:
    for column in ("created_by_user_id", "website_id", "organization_id"):
        op.drop_index(f"ix_wordpress_publishing_jobs_{column}", table_name="wordpress_publishing_jobs")
    op.drop_table("wordpress_publishing_jobs")
    op.drop_index("ix_wordpress_connections_organization_id", table_name="wordpress_connections")
    op.drop_table("wordpress_connections")
