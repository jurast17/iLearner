"""Add Milestone 2 tables: university_profiles, project_sources, research_provider_configs.

Revision ID: 0002_milestone2_schema
Revises: 0001_initial_schema
Create Date: 2026-12-01 00:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_milestone2_schema"
down_revision: Union[str, Sequence[str], None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "university_profiles",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("institution", sa.String(length=255), nullable=True),
        sa.Column("academic_mode", sa.String(length=50), nullable=False),
        sa.Column("source_document_id", sa.String(length=36), nullable=True),
        sa.Column("rules_json", sa.JSON(), nullable=False),
        sa.Column("confidence_map_json", sa.JSON(), nullable=False),
        sa.Column("is_reusable_template", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["source_document_id"], ["project_documents.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )

    with op.batch_alter_table("projects") as batch_op:
        batch_op.add_column(sa.Column("university_profile_id", sa.String(length=36), nullable=True))
        batch_op.create_foreign_key(
            "fk_projects_university_profile_id",
            "university_profiles",
            ["university_profile_id"],
            ["id"],
            ondelete="SET NULL",
        )

    op.create_table(
        "project_sources",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("doi", sa.String(length=255), nullable=True),
        sa.Column("openalex_id", sa.String(length=255), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("authors_json", sa.JSON(), nullable=False),
        sa.Column("publication_year", sa.Integer(), nullable=True),
        sa.Column("venue", sa.String(length=500), nullable=True),
        sa.Column("language", sa.String(length=16), nullable=True),
        sa.Column("source_type", sa.String(length=50), nullable=False),
        sa.Column("url", sa.String(length=1000), nullable=True),
        sa.Column("abstract", sa.Text(), nullable=True),
        sa.Column("is_verified", sa.Boolean(), nullable=False),
        sa.Column("verification_source", sa.String(length=50), nullable=True),
        sa.Column("peer_review_status", sa.String(length=32), nullable=False),
        sa.Column("csl_json", sa.JSON(), nullable=False),
        sa.Column("user_notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_project_sources_project_id"), "project_sources", ["project_id"], unique=False)
    op.create_index(op.f("ix_project_sources_doi"), "project_sources", ["doi"], unique=False)

    op.create_table(
        "research_provider_configs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("provider_name", sa.String(length=50), nullable=False),
        sa.Column("encrypted_api_key", sa.Text(), nullable=True),
        sa.Column("contact_email", sa.String(length=255), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_research_provider_configs_provider_name"),
        "research_provider_configs",
        ["provider_name"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_research_provider_configs_provider_name"), table_name="research_provider_configs")
    op.drop_table("research_provider_configs")
    op.drop_index(op.f("ix_project_sources_doi"), table_name="project_sources")
    op.drop_index(op.f("ix_project_sources_project_id"), table_name="project_sources")
    op.drop_table("project_sources")

    with op.batch_alter_table("projects") as batch_op:
        batch_op.drop_constraint("fk_projects_university_profile_id", type_="foreignkey")
        batch_op.drop_column("university_profile_id")

    op.drop_table("university_profiles")
