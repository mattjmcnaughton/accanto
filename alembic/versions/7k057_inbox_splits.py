"""Inbox splits (TDD 30): a staged transaction may be split in Accanto.

Adds 'split' to staged_transaction.status: the original of a split made in
Accanto, kept so sync still matches its source transaction while its lines
wait in the Inbox. Writes no data and adds no table, so the runtime grants in
docs/api.md need no change.
"""

from alembic import op

revision = "7k057"
down_revision = "7j056"
branch_labels = None
depends_on = None

OLD = "'waiting', 'skipped', 'recorded', 'conflict', 'removed'"
NEW = f"{OLD}, 'split'"


def upgrade():
    op.drop_constraint("staged_transaction_status_check", "staged_transaction")
    op.create_check_constraint(
        "staged_transaction_status_check", "staged_transaction", f"status IN ({NEW})"
    )


def downgrade():
    # Rejoins every split before narrowing the statuses again. A recorded
    # line's actual entry stays; only its Inbox line goes.
    op.execute(
        "DELETE FROM staged_transaction l USING staged_transaction o "
        "WHERE o.status = 'split' AND l.source_id = o.source_id "
        "AND l.parent_ref = o.source_ref AND l.source_ref LIKE '%~%'"
    )
    op.execute(
        "UPDATE staged_transaction SET status = 'waiting' WHERE status = 'split'"
    )
    op.drop_constraint("staged_transaction_status_check", "staged_transaction")
    op.create_check_constraint(
        "staged_transaction_status_check", "staged_transaction", f"status IN ({OLD})"
    )
