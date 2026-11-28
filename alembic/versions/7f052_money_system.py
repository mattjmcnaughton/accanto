"""Money system (TDD 27): numbered, immutable versions per Entity.

money_system_version holds each saved version's Markdown body, an optional
note, who saved it and through which interface; money_system_version_routine
holds the Routines each version links. Versions are append-only: the runtime
role gets SELECT and INSERT, never UPDATE or DELETE. Not financial records;
additive only and nothing is backfilled. Reapply the runtime grants in
docs/api.md for accanto_app after upgrading.
"""

import sqlalchemy as sa

from alembic import op

revision = "7f052"
down_revision = "7e051"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "money_system_version",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("uuid", sa.Uuid(), nullable=False, unique=True),
        sa.Column(
            "entity_id", sa.BigInteger(), sa.ForeignKey("entity.id"), nullable=False
        ),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("note", sa.String(200), nullable=False, server_default=""),
        sa.Column(
            "created_by", sa.BigInteger(), sa.ForeignKey("app_user.id"), nullable=False
        ),
        sa.Column("created_interface", sa.String(20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("id", "entity_id"),
        sa.UniqueConstraint("entity_id", "number"),
        sa.CheckConstraint("number >= 1"),
        sa.CheckConstraint("char_length(body) BETWEEN 1 AND 20000"),
    )
    op.create_table(
        "money_system_version_routine",
        sa.Column("version_id", sa.BigInteger(), nullable=False),
        sa.Column("routine_id", sa.BigInteger(), nullable=False),
        sa.Column("entity_id", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("version_id", "routine_id"),
        sa.ForeignKeyConstraint(
            ["version_id", "entity_id"],
            ["money_system_version.id", "money_system_version.entity_id"],
        ),
        sa.ForeignKeyConstraint(
            ["routine_id", "entity_id"], ["routine.id", "routine.entity_id"]
        ),
    )
    op.execute("""
        CREATE FUNCTION reject_money_system_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'money system versions are immutable'; END $$
    """)
    for name in ("money_system_version", "money_system_version_routine"):
        op.execute(f"""
            CREATE TRIGGER {name}_immutable BEFORE UPDATE OR DELETE ON {name}
            FOR EACH ROW EXECUTE FUNCTION reject_money_system_mutation()
        """)


def downgrade():
    op.drop_table("money_system_version_routine")
    op.drop_table("money_system_version")
    op.execute("DROP FUNCTION reject_money_system_mutation()")
