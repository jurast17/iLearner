"""Add Milestone 4 tables: verification_reports, presentations, presentation_slides.

Revision ID: 0004_milestone4_verification_presentations
Revises: 0003_milestone3_writing
Create Date: 2026-12-04 18:05:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004_milestone4_verification_presentations"
down_revision: Union[str, Sequence[str], None] = "0003_milestone3_writing"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "verification_reports",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("draft_id", sa.String(length=36), nullable=False),
        sa.Column("scope_summary", sa.String(length=255), nullable=False),
        sa.Column("summary_json", sa.JSON(), nullable=False),
        sa.Column("similarity_matches_json", sa.JSON(), nullable=False),
        sa.Column("issues_json", sa.JSON(), nullable=False),
        sa.Column("model_used", sa.String(length=100), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False),
        sa.Column("completion_tokens", sa.Integer(), nullable=False),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["draft_id"], ["writing_drafts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_verification_reports_draft_id"), "verification_reports", ["draft_id"], unique=False
    )
    op.create_index(
        op.f("ix_verification_reports_project_id"), "verification_reports", ["project_id"], unique=False
    )

    op.create_table(
        "presentations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("draft_id", sa.String(length=36), nullable=True),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("presentation_type", sa.String(length=50), nullable=False),
        sa.Column("language", sa.String(length=10), nullable=False),
        sa.Column("theme", sa.String(length=50), nullable=False),
        sa.Column("content_density", sa.String(length=30), nullable=False),
        sa.Column("target_slide_count", sa.Integer(), nullable=False),
        sa.Column("include_speaker_notes", sa.Boolean(), nullable=False),
        sa.Column("include_citations", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["draft_id"], ["writing_drafts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_presentations_project_id"), "presentations", ["project_id"], unique=False
    )

    op.create_table(
        "presentation_slides",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("presentation_id", sa.String(length=36), nullable=False),
        sa.Column("slide_order", sa.Integer(), nullable=False),
        sa.Column("layout_type", sa.String(length=50), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("content_json", sa.JSON(), nullable=False),
        sa.Column("speaker_notes", sa.Text(), nullable=False),
        sa.Column("mapped_source_ids_json", sa.JSON(), nullable=False),
        sa.Column("warnings_json", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["presentation_id"], ["presentations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_presentation_slides_presentation_id"),
        "presentation_slides",
        ["presentation_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_presentation_slides_presentation_id"), table_name="presentation_slides")
    op.drop_table("presentation_slides")
    op.drop_index(op.f("ix_presentations_project_id"), table_name="presentations")
    op.drop_table("presentations")
    op.drop_index(op.f("ix_verification_reports_project_id"), table_name="verification_reports")
    op.drop_index(op.f("ix_verification_reports_draft_id"), table_name="verification_reports")
    op.drop_table("verification_reports")
