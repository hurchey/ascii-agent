"""add questions from other agents

Revision ID: d4e8a1c7f2b9
Revises: 3ca50079d303
Create Date: 2026-12-12 17:30:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d4e8a1c7f2b9"
down_revision: str | Sequence[str] | None = "3ca50079d303"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

REASONS = "'merge_pr', 'deploy', 'spend', 'create_agent', 'secrets', 'give_up'"


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column("approvals", "task_id", nullable=True)
    op.drop_constraint("approvalreason", "approvals", type_="check")
    op.create_check_constraint(
        "approvalreason", "approvals", f"reason IN ({REASONS}, 'question')"
    )
    op.create_check_constraint(
        "question_has_no_task", "approvals", "(reason = 'question') = (task_id IS NULL)"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DELETE FROM approvals WHERE reason = 'question'")
    op.drop_constraint("question_has_no_task", "approvals", type_="check")
    op.drop_constraint("approvalreason", "approvals", type_="check")
    op.create_check_constraint("approvalreason", "approvals", f"reason IN ({REASONS})")
    op.alter_column("approvals", "task_id", nullable=False)
