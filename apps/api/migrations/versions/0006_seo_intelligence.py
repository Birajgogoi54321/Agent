"""Add source-backed SEO websites, research sources, keywords, and observations."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0006_seo_intelligence"
down_revision: Union[str, None] = "0005_workflows"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "seo_websites",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("domain", sa.String(length=253), nullable=False),
        sa.Column("niche", sa.String(length=200), nullable=True),
        sa.Column("country", sa.String(length=8), nullable=True),
        sa.Column("language", sa.String(length=16), server_default="en", nullable=False),
        sa.Column("target_audience", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("organization_id", "domain", name="uq_seo_websites_org_domain"),
    )
    op.create_index("ix_seo_websites_organization_id", "seo_websites", ["organization_id"])

    op.create_table(
        "research_sources",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("website_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("canonical_url", sa.String(length=2048), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("excerpt", sa.Text(), nullable=True),
        sa.Column("confidence", sa.Float(), server_default="0.5", nullable=False),
        sa.Column("verified", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["website_id"], ["seo_websites.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("organization_id", "canonical_url", name="uq_research_sources_org_url"),
    )
    op.create_index("ix_research_sources_organization_id", "research_sources", ["organization_id"])
    op.create_index("ix_research_sources_website_id", "research_sources", ["website_id"])

    op.create_table(
        "keyword_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("website_id", sa.Integer(), nullable=True),
        sa.Column("keyword", sa.String(length=300), nullable=False),
        sa.Column("country", sa.String(length=8), server_default="US", nullable=False),
        sa.Column("language", sa.String(length=16), server_default="en", nullable=False),
        sa.Column("search_intent", sa.String(length=32), nullable=True),
        sa.Column("cluster_id", sa.String(length=128), nullable=True),
        sa.Column("is_long_tail", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["website_id"], ["seo_websites.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "organization_id",
            "website_id",
            "keyword",
            "country",
            "language",
            name="uq_keywords_org_site_keyword_locale",
        ),
    )
    op.create_index("ix_keyword_records_organization_id", "keyword_records", ["organization_id"])
    op.create_index("ix_keyword_records_website_id", "keyword_records", ["website_id"])
    op.create_index("ix_keyword_records_cluster_id", "keyword_records", ["cluster_id"])

    op.create_table(
        "keyword_observations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("keyword_id", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("search_volume", sa.Integer(), nullable=True),
        sa.Column("difficulty", sa.Float(), nullable=True),
        sa.Column("cpc", sa.Float(), nullable=True),
        sa.Column("competition", sa.Float(), nullable=True),
        sa.Column("trend_direction", sa.String(length=16), nullable=True),
        sa.Column("serp_json", sa.Text(), nullable=True),
        sa.Column("search_intent", sa.String(length=32), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["keyword_id"], ["keyword_records.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_id"], ["research_sources.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_keyword_observations_organization_id", "keyword_observations", ["organization_id"])
    op.create_index("ix_keyword_observations_keyword_id", "keyword_observations", ["keyword_id"])
    op.create_index("ix_keyword_observations_source_id", "keyword_observations", ["source_id"])

    op.create_table(
        "seo_niche_reports",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("website_id", sa.Integer(), nullable=True),
        sa.Column("niche", sa.String(length=200), nullable=False),
        sa.Column("report_json", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Float(), server_default="0.5", nullable=False),
        sa.Column("evidence_timestamp", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["website_id"], ["seo_websites.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_seo_niche_reports_organization_id", "seo_niche_reports", ["organization_id"])
    op.create_index("ix_seo_niche_reports_website_id", "seo_niche_reports", ["website_id"])

    op.create_table(
        "seo_trend_observations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("website_id", sa.Integer(), nullable=True),
        sa.Column("source_id", sa.Integer(), nullable=True),
        sa.Column("topic", sa.String(length=300), nullable=False),
        sa.Column("observation_type", sa.String(length=32), nullable=False),
        sa.Column("direction", sa.String(length=16), nullable=True),
        sa.Column("evidence_json", sa.Text(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["website_id"], ["seo_websites.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_id"], ["research_sources.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_seo_trend_observations_organization_id", "seo_trend_observations", ["organization_id"])
    op.create_index("ix_seo_trend_observations_website_id", "seo_trend_observations", ["website_id"])
    op.create_index("ix_seo_trend_observations_source_id", "seo_trend_observations", ["source_id"])


def downgrade() -> None:
    op.drop_index("ix_seo_trend_observations_source_id", table_name="seo_trend_observations")
    op.drop_index("ix_seo_trend_observations_website_id", table_name="seo_trend_observations")
    op.drop_index("ix_seo_trend_observations_organization_id", table_name="seo_trend_observations")
    op.drop_table("seo_trend_observations")
    op.drop_index("ix_seo_niche_reports_website_id", table_name="seo_niche_reports")
    op.drop_index("ix_seo_niche_reports_organization_id", table_name="seo_niche_reports")
    op.drop_table("seo_niche_reports")
    op.drop_index("ix_keyword_observations_source_id", table_name="keyword_observations")
    op.drop_index("ix_keyword_observations_keyword_id", table_name="keyword_observations")
    op.drop_index("ix_keyword_observations_organization_id", table_name="keyword_observations")
    op.drop_table("keyword_observations")
    op.drop_index("ix_keyword_records_cluster_id", table_name="keyword_records")
    op.drop_index("ix_keyword_records_website_id", table_name="keyword_records")
    op.drop_index("ix_keyword_records_organization_id", table_name="keyword_records")
    op.drop_table("keyword_records")
    op.drop_index("ix_research_sources_website_id", table_name="research_sources")
    op.drop_index("ix_research_sources_organization_id", table_name="research_sources")
    op.drop_table("research_sources")
    op.drop_index("ix_seo_websites_organization_id", table_name="seo_websites")
    op.drop_table("seo_websites")
