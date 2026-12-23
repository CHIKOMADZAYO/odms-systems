"""Ensure each order has at most one pending or successful payment."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f9e2c41a8b73"
down_revision: Union[str, Sequence[str], None] = "c77d82ebd785"
branch_labels = None
depends_on = None


def upgrade() -> None:
    active_statuses = sa.text("status IN ('PENDING', 'SUCCEEDED')")
    op.create_index(
        "uq_payment_active_order",
        "payment",
        ["order_id"],
        unique=True,
        sqlite_where=active_statuses,
        postgresql_where=active_statuses,
    )


def downgrade() -> None:
    op.drop_index("uq_payment_active_order", table_name="payment")
