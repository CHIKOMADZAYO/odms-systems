"""Persist payment lifecycle history and outbox commands."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel


revision: str = "bd7a8e10c5f4"
down_revision: Union[str, Sequence[str], None] = "f9e2c41a8b73"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "payment_event",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("payment_id", sa.Integer(), nullable=False),
        sa.Column("event_type", sqlmodel.sql.sqltypes.AutoString(length=50), nullable=False),
        sa.Column("source", sqlmodel.sql.sqltypes.AutoString(length=30), nullable=False),
        sa.Column("previous_status", sqlmodel.sql.sqltypes.AutoString(length=20), nullable=True),
        sa.Column("new_status", sqlmodel.sql.sqltypes.AutoString(length=20), nullable=True),
        sa.Column("occurred_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=False),
        sa.Column("note", sqlmodel.sql.sqltypes.AutoString(length=500), nullable=True),
        sa.ForeignKeyConstraint(["payment_id"], ["payment.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_payment_event_event_type", "payment_event", ["event_type"])
    op.create_index("ix_payment_event_occurred_at", "payment_event", ["occurred_at"])
    op.create_index("ix_payment_event_payment_id", "payment_event", ["payment_id"])

    op.create_table(
        "payment_outbox",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("payment_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.Enum("PENDING", "PROCESSING", "DISPATCHED", "FAILED", "INDETERMINATE", name="paymentoutboxstatus"), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=False),
        sa.Column("claimed_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=True),
        sa.Column("finished_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=True),
        sa.Column("last_error", sqlmodel.sql.sqltypes.AutoString(length=500), nullable=True),
        sa.ForeignKeyConstraint(["payment_id"], ["payment.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("payment_id"),
    )
    op.create_index("ix_payment_outbox_payment_id", "payment_outbox", ["payment_id"])
    op.create_index("ix_payment_outbox_status", "payment_outbox", ["status"])


def downgrade() -> None:
    op.drop_index("ix_payment_outbox_status", table_name="payment_outbox")
    op.drop_index("ix_payment_outbox_payment_id", table_name="payment_outbox")
    op.drop_table("payment_outbox")
    op.drop_index("ix_payment_event_payment_id", table_name="payment_event")
    op.drop_index("ix_payment_event_occurred_at", table_name="payment_event")
    op.drop_index("ix_payment_event_event_type", table_name="payment_event")
    op.drop_table("payment_event")
