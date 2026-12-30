"""Add image generation jobs and Appwrite-backed media metadata."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0008_image_studio"
down_revision: Union[str, None] = "0007_content_production"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "image_generation_jobs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("celery_task_id", sa.String(length=255), nullable=True),
        sa.Column("provider", sa.String(length=32), server_default="openai", nullable=False),
        sa.Column("model_id", sa.String(length=200), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("size", sa.String(length=16), nullable=False),
        sa.Column("quality", sa.String(length=16), nullable=False),
        sa.Column("alt_text", sa.String(length=500), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="Queued", nullable=False),
        sa.Column("error_type", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('Queued', 'Generating', 'Completed', 'Failed')",
            name="ck_image_generation_jobs_status",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("celery_task_id", name="uq_image_generation_jobs_celery_task_id"),
    )
    op.create_index(
        "ix_image_generation_jobs_organization_id",
        "image_generation_jobs",
        ["organization_id"],
    )
    op.create_index(
        "ix_image_generation_jobs_created_by_user_id",
        "image_generation_jobs",
        ["created_by_user_id"],
    )

    op.create_table(
        "media_assets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("owner_user_id", sa.Integer(), nullable=True),
        sa.Column("generation_job_id", sa.Integer(), nullable=True),
        sa.Column("appwrite_asset_id", sa.String(length=36), nullable=False),
        sa.Column("appwrite_file_id", sa.String(length=36), nullable=False),
        sa.Column("bucket_id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=120), server_default="image/webp", nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("alt_text", sa.String(length=500), nullable=True),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("model_id", sa.String(length=200), nullable=False),
        sa.Column("attribution", sa.String(length=500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["generation_job_id"], ["image_generation_jobs.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("appwrite_asset_id", name="uq_media_assets_appwrite_asset_id"),
        sa.UniqueConstraint("appwrite_file_id", name="uq_media_assets_appwrite_file_id"),
        sa.UniqueConstraint("generation_job_id", name="uq_media_assets_generation_job_id"),
    )
    for column in ("organization_id", "owner_user_id", "generation_job_id"):
        op.create_index(f"ix_media_assets_{column}", "media_assets", [column])


def downgrade() -> None:
    for column in ("generation_job_id", "owner_user_id", "organization_id"):
        op.drop_index(f"ix_media_assets_{column}", table_name="media_assets")
    op.drop_table("media_assets")

    for column in ("created_by_user_id", "organization_id"):
        op.drop_index(f"ix_image_generation_jobs_{column}", table_name="image_generation_jobs")
    op.drop_table("image_generation_jobs")
