"""Add singleton user_profile table for local student identity and defaults.

Revision ID: 0005_user_profile
Revises: 0004_milestone4_verification_presentations
Create Date: 2026-12-04 19:15:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005_user_profile"
down_revision: Union[str, Sequence[str], None] = "0004_milestone4_verification_presentations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "user_profile",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("institution", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("faculty_group", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("default_academic_language", sa.String(length=10), nullable=False, server_default="uk"),
        sa.Column(
            "default_citation_style",
            sa.String(length=50),
            nullable=False,
            server_default="dstu-8302-2015",
        ),
        sa.Column("avatar_initials", sa.String(length=4), nullable=False, server_default=""),
        sa.Column("avatar_color", sa.String(length=24), nullable=False, server_default="aqua"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("user_profile")
