"""Dated targets (TDD 29): a balance target on investments, a goal target date.

Additive only. investment.balance_target and balance_target_date are set
together or both null; saving_goal.target_date needs the goal's Saving target.
Nothing is backfilled: every existing row keeps null. The on-track check is
computed on read and never stored. Adds no table, so the runtime grants in
docs/api.md need no change.
"""

import sqlalchemy as sa

from alembic import op

revision = "7j056"
down_revision = "7i055"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("investment", sa.Column("balance_target", sa.Numeric(14, 2)))
    op.add_column("investment", sa.Column("balance_target_date", sa.Date()))
    op.create_check_constraint(
        "investment_balance_target_check",
        "investment",
        "(balance_target IS NULL AND balance_target_date IS NULL) OR "
        "(balance_target BETWEEN 0.01 AND 999999999.99 "
        "AND balance_target_date IS NOT NULL)",
    )
    op.add_column("saving_goal", sa.Column("target_date", sa.Date()))
    op.create_check_constraint(
        "saving_goal_target_date_check",
        "saving_goal",
        "target_date IS NULL OR target IS NOT NULL",
    )


def downgrade():
    op.drop_constraint("saving_goal_target_date_check", "saving_goal")
    op.drop_column("saving_goal", "target_date")
    op.drop_constraint("investment_balance_target_check", "investment")
    op.drop_column("investment", "balance_target_date")
    op.drop_column("investment", "balance_target")
