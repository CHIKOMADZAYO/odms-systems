from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING

from sqlalchemy import Column, Index, Numeric, text
from sqlmodel import Field, Relationship, SQLModel

if TYPE_CHECKING:
    from .order import Order  # noqa: F401


class PaymentMethodEnum(str, Enum):
    MPESA = "mpesa"
    CASH = "cash"
    CARD = "card"


class PaymentStatusEnum(str, Enum):
    PENDING = "pending"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    REFUNDED = "refunded"


class Payment(SQLModel, table=True):
    __tablename__ = "payment"
    __table_args__ = (
        Index(
            "uq_payment_active_order",
            "order_id",
            unique=True,
            sqlite_where=text("status IN ('PENDING', 'SUCCEEDED')"),
            postgresql_where=text("status IN ('PENDING', 'SUCCEEDED')"),
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    order_id: int = Field(foreign_key="order.id", index=True)
    amount: Decimal = Field(gt=0, sa_column=Column(Numeric(12, 2), nullable=False))
    payment_date: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    payment_method: PaymentMethodEnum = Field(default=PaymentMethodEnum.MPESA)
    status: PaymentStatusEnum = Field(default=PaymentStatusEnum.PENDING, index=True)
    phone_number: str | None = Field(default=None, max_length=30)
    provider_request_id: str | None = Field(default=None, unique=True, max_length=120)
    provider_receipt_number: str | None = Field(default=None, unique=True, max_length=120)

    order: "Order" = Relationship(back_populates="payments")
