from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, SQLModel


class NotificationStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    SENT = "sent"
    FAILED = "failed"
    INDETERMINATE = "indeterminate"


class NotificationOutbox(SQLModel, table=True):
    """Durable SMS request created with the order status change."""

    __tablename__ = "notification_outbox"
    __table_args__ = (UniqueConstraint("event_key", name="uq_notification_event_key"),)

    id: int | None = Field(default=None, primary_key=True)
    event_key: str = Field(max_length=120, index=True)
    event_type: str = Field(max_length=50, index=True)
    recipient: str = Field(max_length=30)
    message: str = Field(max_length=500)
    status: NotificationStatus = Field(default=NotificationStatus.PENDING, index=True)
    attempt_count: int = Field(default=0, ge=0)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    next_attempt_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    finished_at: datetime | None = None
    last_error: str | None = Field(default=None, max_length=500)
