"""add improve task source

Revision ID: 9c41d7e2b6a3
Revises: 77937a72722b
Create Date: 2026-12-10 18:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "9c41d7e2b6a3"
down_revision: str | Sequence[str] | None = "77937a72722b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint("tasksource", "tasks", type_="check")
    op.create_check_constraint(
        "tasksource", "tasks", "source IN ('console', 'discord', 'goal', 'improve')"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("tasksource", "tasks", type_="check")
    op.create_check_constraint("tasksource", "tasks", "source IN ('console', 'discord', 'goal')")
