from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.payment import PaymentMethodEnum, PaymentStatusEnum


class PaymentCreate(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    phone_number: str = Field(min_length=9, max_length=30)
    email: EmailStr | None = None
    order_id: int


class PaymentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: int
    amount: Decimal
    payment_date: datetime
    payment_method: PaymentMethodEnum
    status: PaymentStatusEnum
    phone_number: str | None = None
    provider_receipt_number: str | None = None


class PaymentUpdate(BaseModel):
    # Intended for trusted callback/service code; never accept this from a public client.
    status: PaymentStatusEnum | None = None
    provider_receipt_number: str | None = None
