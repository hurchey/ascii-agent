"""reject waitlist entries

Revision ID: 28cce0b00323
Revises: 11cf864aee17
Create Date: 2026-12-10 15:20:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "28cce0b00323"
down_revision: str | Sequence[str] | None = "11cf864aee17"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint("waitliststatus", "waitlist_entries", type_="check")
    op.create_check_constraint(
        "waitliststatus", "waitlist_entries", "status IN ('pending', 'approved', 'rejected')"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("waitliststatus", "waitlist_entries", type_="check")
    op.create_check_constraint(
        "waitliststatus", "waitlist_entries", "status IN ('pending', 'approved')"
    )
