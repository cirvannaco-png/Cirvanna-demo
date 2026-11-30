"""Add a separate audit record for human acknowledgment of operations alerts.

Revision ID: 20261130_0017
Revises: 20261121_0016
"""
from alembic import op
import sqlalchemy as sa

revision = "20261130_0017"
down_revision = "20261121_0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_commerce_outbox_event_type_created",
        "commerce_outbox_events",
        ["event_type", "created_at"],
    )
    op.create_table(
        "commerce_manual_review_acknowledgements",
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
        "commerce_manual_review_acknowledgements",
        ["acknowledged_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_commerce_outbox_event_type_created", table_name="commerce_outbox_events")
    op.drop_index(
        "ix_commerce_manual_review_ack_created",
        table_name="commerce_manual_review_acknowledgements",
    )
    op.drop_table("commerce_manual_review_acknowledgements")
