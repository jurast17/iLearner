"""Add Milestone 3 tables: writing_drafts, draft_sections, section_versions, agent_runs.

Revision ID: 0003_milestone3_writing
Revises: 0002_milestone2_schema
Create Date: 2026-12-04 00:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003_milestone3_writing"
down_revision: Union[str, Sequence[str], None] = "0002_milestone2_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "writing_drafts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("writing_mode", sa.String(length=50), nullable=False),
        sa.Column("citation_style", sa.String(length=50), nullable=False),
        sa.Column("outline_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("max_revision_cycles", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_writing_drafts_project_id"), "writing_drafts", ["project_id"], unique=False)

    op.create_table(
        "draft_sections",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("draft_id", sa.String(length=36), nullable=False),
        sa.Column("section_order", sa.Integer(), nullable=False),
        sa.Column("heading", sa.String(length=255), nullable=False),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("instructions", sa.Text(), nullable=True),
        sa.Column("target_words", sa.Integer(), nullable=True),
        sa.Column("mapped_source_ids_json", sa.JSON(), nullable=False),
        sa.Column("content_markdown", sa.Text(), nullable=False),
        sa.Column("word_count", sa.Integer(), nullable=False),
        sa.Column("current_cycle", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["draft_id"], ["writing_drafts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_draft_sections_draft_id"), "draft_sections", ["draft_id"], unique=False)

    op.create_table(
        "section_versions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("section_id", sa.String(length=36), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("content_markdown", sa.Text(), nullable=False),
        sa.Column("change_summary", sa.String(length=255), nullable=True),
        sa.Column("created_by", sa.String(length=50), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["section_id"], ["draft_sections.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_section_versions_section_id"), "section_versions", ["section_id"], unique=False)

    op.create_table(
        "agent_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("draft_id", sa.String(length=36), nullable=False),
        sa.Column("section_id", sa.String(length=36), nullable=True),
        sa.Column("agent_role", sa.String(length=50), nullable=False),
        sa.Column("cycle_number", sa.Integer(), nullable=False),
        sa.Column("model_used", sa.String(length=100), nullable=True),
        sa.Column("structured_output_json", sa.JSON(), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False),
        sa.Column("completion_tokens", sa.Integer(), nullable=False),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["draft_id"], ["writing_drafts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["section_id"], ["draft_sections.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_agent_runs_draft_id"), "agent_runs", ["draft_id"], unique=False)
    op.create_index(op.f("ix_agent_runs_section_id"), "agent_runs", ["section_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_agent_runs_section_id"), table_name="agent_runs")
    op.drop_index(op.f("ix_agent_runs_draft_id"), table_name="agent_runs")
    op.drop_table("agent_runs")
    op.drop_index(op.f("ix_section_versions_section_id"), table_name="section_versions")
    op.drop_table("section_versions")
    op.drop_index(op.f("ix_draft_sections_draft_id"), table_name="draft_sections")
    op.drop_table("draft_sections")
    op.drop_index(op.f("ix_writing_drafts_project_id"), table_name="writing_drafts")
    op.drop_table("writing_drafts")
