"""add message tasks

Revision ID: b3f1c9d2e4a7
Revises: 9c41d7e2b6a3
Create Date: 2026-12-10 18:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b3f1c9d2e4a7"
down_revision: str | Sequence[str] | None = "9c41d7e2b6a3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("tasks", "agent_definitions")


def upgrade() -> None:
    """Upgrade schema."""
    for table in TABLES:
        op.drop_constraint("taskkind", table, type_="check")
        op.create_check_constraint("taskkind", table, "kind IN ('code', 'research', 'message')")


def downgrade() -> None:
    """Downgrade schema."""
    for table in TABLES:
        op.drop_constraint("taskkind", table, type_="check")
        op.create_check_constraint("taskkind", table, "kind IN ('code', 'research')")
