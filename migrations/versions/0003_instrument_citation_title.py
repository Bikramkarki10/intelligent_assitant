"""Instruments get the title they are cited by.

An Act is cited by its title (``सार्वजनिक अभिलेख ऐन, २०८१``). A directive is
cited by its compilation and number (``एकीकृत निर्देशन (“घ” वर्ग), २०८१ को
निर्देशन नं. १/०८१``), which is not its subject title. The citation grammar
renders full citations from these columns, never from provision text.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-13
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE instrument ADD COLUMN citation_title_ne text;"
        "ALTER TABLE instrument ADD COLUMN citation_title_en text;"
        "ALTER TABLE instrument ADD COLUMN number int;"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE instrument DROP COLUMN number;"
        "ALTER TABLE instrument DROP COLUMN citation_title_en;"
        "ALTER TABLE instrument DROP COLUMN citation_title_ne;"
    )
