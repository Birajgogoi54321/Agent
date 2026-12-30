"""Add tenant-scoped content articles, revisions, and fact checks."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0007_content_production"
down_revision: Union[str, None] = "0006_seo_intelligence"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "content_articles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("website_id", sa.Integer(), nullable=False),
        sa.Column("keyword_id", sa.Integer(), nullable=True),
        sa.Column("agent_id", sa.Integer(), nullable=True),
        sa.Column("agent_task_id", sa.Integer(), nullable=True),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("celery_task_id", sa.String(length=255), nullable=True),
        sa.Column("working_title", sa.String(length=300), nullable=False),
        sa.Column("brief", sa.Text(), nullable=False),
        sa.Column("target_word_count", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=True),
        sa.Column("seo_title", sa.String(length=120), nullable=True),
        sa.Column("meta_description", sa.String(length=320), nullable=True),
        sa.Column("outline_json", sa.Text(), nullable=True),
        sa.Column("body_markdown", sa.Text(), nullable=True),
        sa.Column("quality_report_json", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=24), server_default="Queued", nullable=False),
        sa.Column("error_type", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('Queued', 'Generating', 'Draft', 'NeedsReview', 'NeedsRevision', 'Approved', 'Failed')",
            name="ck_content_articles_status",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["website_id"], ["seo_websites.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["keyword_id"], ["keyword_records.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["agent_task_id"], ["agent_tasks.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("agent_task_id", name="uq_content_articles_agent_task_id"),
        sa.UniqueConstraint("celery_task_id", name="uq_content_articles_celery_task_id"),
    )
    for column in (
        "organization_id",
        "website_id",
        "keyword_id",
        "agent_id",
        "created_by_user_id",
    ):
        op.create_index(f"ix_content_articles_{column}", "content_articles", [column])

    op.create_table(
        "content_article_sources",
        sa.Column("article_id", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["article_id"], ["content_articles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_id"], ["research_sources.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("article_id", "source_id"),
    )

    op.create_table(
        "content_revisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("article_id", sa.Integer(), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("seo_title", sa.String(length=120), nullable=False),
        sa.Column("meta_description", sa.String(length=320), nullable=False),
        sa.Column("outline_json", sa.Text(), nullable=False),
        sa.Column("body_markdown", sa.Text(), nullable=False),
        sa.Column("change_summary", sa.String(length=500), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["article_id"], ["content_articles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("article_id", "revision_number", name="uq_content_revisions_article_number"),
    )
    for column in ("organization_id", "article_id", "created_by_user_id"):
        op.create_index(f"ix_content_revisions_{column}", "content_revisions", [column])

    op.create_table(
        "content_fact_checks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("article_id", sa.Integer(), nullable=False),
        sa.Column("claim", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="NeedsReview", nullable=False),
        sa.Column("evidence_source_id", sa.Integer(), nullable=True),
        sa.Column("reviewer_note", sa.Text(), nullable=True),
        sa.Column("reviewed_by_user_id", sa.Integer(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "status IN ('NeedsReview', 'Verified', 'Unsupported', 'Unclear')",
            name="ck_content_fact_checks_status",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["article_id"], ["content_articles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["evidence_source_id"], ["research_sources.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reviewed_by_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    for column in (
        "organization_id",
        "article_id",
        "evidence_source_id",
        "reviewed_by_user_id",
    ):
        op.create_index(f"ix_content_fact_checks_{column}", "content_fact_checks", [column])


def downgrade() -> None:
    for column in (
        "reviewed_by_user_id",
        "evidence_source_id",
        "article_id",
        "organization_id",
    ):
        op.drop_index(f"ix_content_fact_checks_{column}", table_name="content_fact_checks")
    op.drop_table("content_fact_checks")

    for column in ("created_by_user_id", "article_id", "organization_id"):
        op.drop_index(f"ix_content_revisions_{column}", table_name="content_revisions")
    op.drop_table("content_revisions")

    op.drop_table("content_article_sources")
    for column in (
        "created_by_user_id",
        "agent_id",
        "keyword_id",
        "website_id",
        "organization_id",
    ):
        op.drop_index(f"ix_content_articles_{column}", table_name="content_articles")
    op.drop_table("content_articles")
