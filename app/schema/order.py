from pydantic import BaseModel

from app.models.order import OrderStatusEnum


class OrderStatusUpdate(BaseModel):
    status: OrderStatusEnum


class OrderStatusRead(BaseModel):
    id: int
    status: OrderStatusEnum
