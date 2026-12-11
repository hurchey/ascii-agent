"""add goals

Revision ID: 77937a72722b
Revises: 28cce0b00323
Create Date: 2026-12-10 15:39:52.934941

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "77937a72722b"
down_revision: str | Sequence[str] | None = "28cce0b00323"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "goals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("prompt", sa.String(), nullable=False),
        sa.Column("schedule", sa.String(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "active",
                "paused",
                "done",
                name="goalstatus",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.add_column("tasks", sa.Column("goal_id", sa.Uuid(), nullable=True))
    op.create_index("ix_tasks_goal_id", "tasks", ["goal_id"], unique=False)
    op.create_foreign_key("tasks_goal_id_fkey", "tasks", "goals", ["goal_id"], ["id"])
    op.drop_constraint("tasksource", "tasks", type_="check")
    op.create_check_constraint("tasksource", "tasks", "source IN ('console', 'discord', 'goal')")


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("tasksource", "tasks", type_="check")
    op.create_check_constraint("tasksource", "tasks", "source IN ('console', 'discord')")
    op.drop_constraint("tasks_goal_id_fkey", "tasks", type_="foreignkey")
    op.drop_index("ix_tasks_goal_id", table_name="tasks")
    op.drop_column("tasks", "goal_id")
    op.drop_table("goals")
