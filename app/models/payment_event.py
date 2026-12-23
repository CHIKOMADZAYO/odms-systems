from datetime import datetime, timezone
from enum import Enum

from sqlmodel import Field, SQLModel


class PaymentOutboxStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    DISPATCHED = "dispatched"
    FAILED = "failed"
    INDETERMINATE = "indeterminate"


class PaymentEvent(SQLModel, table=True):
    """Append-only audit entry for a payment lifecycle change."""

    __tablename__ = "payment_event"

    id: int | None = Field(default=None, primary_key=True)
    payment_id: int = Field(foreign_key="payment.id", index=True, ondelete="CASCADE")
    event_type: str = Field(max_length=50, index=True)
    source: str = Field(max_length=30)
    previous_status: str | None = Field(default=None, max_length=20)
    new_status: str | None = Field(default=None, max_length=20)
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
    note: str | None = Field(default=None, max_length=500)


class PaymentOutbox(SQLModel, table=True):
    """Durable command to dispatch a payment request to M-Pesa."""

    __tablename__ = "payment_outbox"

    id: int | None = Field(default=None, primary_key=True)
    payment_id: int = Field(
        foreign_key="payment.id", unique=True, index=True, ondelete="CASCADE"
    )
    status: PaymentOutboxStatus = Field(default=PaymentOutboxStatus.PENDING, index=True)
    attempt_count: int = Field(default=0, ge=0)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    claimed_at: datetime | None = None
    finished_at: datetime | None = None
    last_error: str | None = Field(default=None, max_length=500)
