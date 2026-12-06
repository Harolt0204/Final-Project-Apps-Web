"""School administrators (DEC-42).

An administrator account may be tied to one school. With `users.school_id` set, the
administrator manages only that school (its students' theses, its students and
professors, their accounts and reports). Without it, the account is general
coordination, as before. Only administrator accounts may have a school.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-06
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE users ADD COLUMN school_id INT NULL AFTER professor_id")
    op.execute(
        "ALTER TABLE users ADD CONSTRAINT fk_users_school_id FOREIGN KEY (school_id) "
        "REFERENCES schools (school_id)"
    )
    op.execute(
        "ALTER TABLE users ADD CONSTRAINT ck_users_school_admin "
        "CHECK (school_id IS NULL OR role = 'admin')"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE users DROP CHECK ck_users_school_admin")
    op.execute("ALTER TABLE users DROP FOREIGN KEY fk_users_school_id")
    op.execute("ALTER TABLE users DROP INDEX fk_users_school_id")
    op.execute("ALTER TABLE users DROP COLUMN school_id")
