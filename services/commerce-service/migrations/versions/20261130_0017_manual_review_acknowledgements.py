"""Add a separate immutable audit record for human acknowledgment of operations alerts.

Revision ID: 20261130_0017
Revises: 20261121_0016
"""
from alembic import op
import sqlalchemy as sa

revision = "20261130_0017"
down_revision = "20261121_0016"
branch_labels = None
depends_on = None

TABLE = "commerce_manual_review_acknowledgements"
FUNCTION = "commerce_manual_review_acknowledgements_reject_mutation"
ROW_TRIGGER = "trg_commerce_manual_review_ack_no_update_delete"
TRUNCATE_TRIGGER = "trg_commerce_manual_review_ack_no_truncate"

POSTGRES_FUNCTION = f"""
CREATE OR REPLACE FUNCTION {FUNCTION}()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'commerce_manual_review_acknowledgements is immutable'
        USING ERRCODE = '55000';
    RETURN NULL;
END;
$$;
"""


def upgrade() -> None:
    op.create_index(
        "ix_commerce_outbox_event_type_created",
        "commerce_outbox_events",
        ["event_type", "created_at"],
    )
    op.create_table(
        TABLE,
        sa.Column(
            "event_id",
            sa.String(length=36),
            sa.ForeignKey("commerce_outbox_events.event_id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("operator_user_id", sa.String(length=128), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("operator_note", sa.String(length=500), nullable=True),
        sa.Column(
            "acknowledged_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "action IN ('acknowledged','escalated')",
            name="ck_commerce_manual_review_ack_action",
        ),
    )
    op.create_index(
        "ix_commerce_manual_review_ack_created",
        TABLE,
        ["acknowledged_at"],
    )

    dialect = op.get_bind().dialect.name
    if dialect == "postgresql":
        op.execute(POSTGRES_FUNCTION)
        op.execute(
            f"""
            CREATE TRIGGER {ROW_TRIGGER}
            BEFORE UPDATE OR DELETE ON {TABLE}
            FOR EACH ROW
            EXECUTE FUNCTION {FUNCTION}()
            """
        )
        op.execute(
            f"""
            CREATE TRIGGER {TRUNCATE_TRIGGER}
            BEFORE TRUNCATE ON {TABLE}
            FOR EACH STATEMENT
            EXECUTE FUNCTION {FUNCTION}()
            """
        )
    elif dialect == "sqlite":
        op.execute(
            f"""
            CREATE TRIGGER {ROW_TRIGGER}
            BEFORE UPDATE ON {TABLE}
            BEGIN
                SELECT RAISE(ABORT, '{TABLE} is immutable');
            END
            """
        )
        op.execute(
            f"""
            CREATE TRIGGER {ROW_TRIGGER}_delete
            BEFORE DELETE ON {TABLE}
            BEGIN
                SELECT RAISE(ABORT, '{TABLE} is immutable');
            END
            """
        )
    else:
        raise RuntimeError(
            f"Unsupported database dialect for manual-review audit immutability: {dialect}"
        )


def downgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "postgresql":
        op.execute(f"DROP TRIGGER IF EXISTS {TRUNCATE_TRIGGER} ON {TABLE}")
        op.execute(f"DROP TRIGGER IF EXISTS {ROW_TRIGGER} ON {TABLE}")
        op.execute(f"DROP FUNCTION IF EXISTS {FUNCTION}()")
    elif dialect == "sqlite":
        op.execute(f"DROP TRIGGER IF EXISTS {ROW_TRIGGER}_delete")
        op.execute(f"DROP TRIGGER IF EXISTS {ROW_TRIGGER}")
    else:
        raise RuntimeError(
            f"Unsupported database dialect for manual-review audit immutability: {dialect}"
        )
    op.drop_index("ix_commerce_outbox_event_type_created", table_name="commerce_outbox_events")
    op.drop_index("ix_commerce_manual_review_ack_created", table_name=TABLE)
    op.drop_table(TABLE)
