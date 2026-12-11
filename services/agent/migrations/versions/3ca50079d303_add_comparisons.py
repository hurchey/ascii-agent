"""add comparisons

Revision ID: 3ca50079d303
Revises: b3f1c9d2e4a7
Create Date: 2026-12-11 13:33:18.203219

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3ca50079d303"
down_revision: str | Sequence[str] | None = "b3f1c9d2e4a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OPEN = sa.text("status IN ('generating', 'ready')")


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "comparisons",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("alternative", sa.String(), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "generating",
                "ready",
                "decided",
                "failed",
                name="comparisonstatus",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column(
            "choice",
            sa.Enum(
                "original",
                "alternative",
                "same",
                name="comparisonchoice",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('generating', 'failed') OR alternative IS NOT NULL",
            name="alternative_when_ready",
        ),
        sa.CheckConstraint("(status = 'decided') = (choice IS NOT NULL)", name="choice_when_decided"),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "one_open_comparison_per_task",
        "comparisons",
        ["task_id"],
        unique=True,
        postgresql_where=OPEN,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("one_open_comparison_per_task", table_name="comparisons", postgresql_where=OPEN)
    op.drop_table("comparisons")
