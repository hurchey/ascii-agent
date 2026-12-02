"""add activity keys

Revision ID: 11cf864aee17
Revises: 657e96f26d6c
Create Date: 2026-12-01 16:45:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "11cf864aee17"
down_revision: str | Sequence[str] | None = "657e96f26d6c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ["task_events", "grades", "model_calls", "profile_entries"]


def upgrade() -> None:
    """Upgrade schema."""
    for table in TABLES:
        op.add_column(table, sa.Column("activity_key", sa.String(), nullable=True))
        op.create_unique_constraint(f"{table}_activity_key_key", table, ["activity_key"])


def downgrade() -> None:
    """Downgrade schema."""
    for table in TABLES:
        op.drop_constraint(f"{table}_activity_key_key", table, type_="unique")
        op.drop_column(table, "activity_key")
