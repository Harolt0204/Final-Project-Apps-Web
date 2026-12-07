"""Private manuscript versions and their similarity checks.

Revision ID: 0013
Revises: 0012
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "manuscript_versions",
        sa.Column("version_id", sa.Integer(), primary_key=True),
        sa.Column(
            "thesis_id",
            sa.Integer(),
            sa.ForeignKey("theses.thesis_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("storage_key", sa.String(32), nullable=False, unique=True),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("thesis_id", "version_number"),
    )
    op.add_column("plagiarism_checks", sa.Column("manuscript_version_id", sa.Integer()))
    op.create_foreign_key(
        "fk_plagiarism_checks_manuscript_version_id",
        "plagiarism_checks",
        "manuscript_versions",
        ["manuscript_version_id"],
        ["version_id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_plagiarism_checks_manuscript_version_id", "plagiarism_checks", type_="foreignkey"
    )
    op.drop_column("plagiarism_checks", "manuscript_version_id")
    op.drop_table("manuscript_versions")
