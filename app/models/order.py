from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Column, Numeric
from sqlmodel import Field, Relationship, SQLModel

if TYPE_CHECKING:
    from .inventory import Product, SerializedItem
    from .payment import Payment
    from .shop import Shop, ShopStaff
    from .users import User


class OrderStatusEnum(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    READY = "ready"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


class OrderSourceEnum(str, Enum):
    WALK_IN = "walk_in"
    WHATSAPP = "whatsapp"
    ONLINE = "online"


class Order(SQLModel, table=True):
    __tablename__ = "order"

    id: int | None = Field(default=None, primary_key=True)
    shop_id: int = Field(foreign_key="shop.id", index=True)
    customer_id: int | None = Field(default=None, foreign_key="user.id", index=True)
    processed_by_staff_id: int | None = Field(default=None, foreign_key="shop_staff.id", index=True)
    source: OrderSourceEnum = Field(default=OrderSourceEnum.WALK_IN)
    status: OrderStatusEnum = Field(default=OrderStatusEnum.PENDING, index=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    customer_name: str | None = Field(default=None, max_length=200)
    customer_phone: str | None = Field(default=None, max_length=30)
    customer_email: str | None = Field(default=None, max_length=254)
    delivery_address: str | None = Field(default=None, max_length=500)

    shop: "Shop" = Relationship(back_populates="orders")
    customer: Optional["User"] = Relationship(back_populates="orders")
    processed_by: Optional["ShopStaff"] = Relationship(back_populates="orders")
    items: list["OrderItem"] = Relationship(back_populates="order")
    status_history: list["OrderStatusHistory"] = Relationship(back_populates="order")
    payments: list["Payment"] = Relationship(back_populates="order")


class OrderItem(SQLModel, table=True):
    __tablename__ = "order_item"

    id: int | None = Field(default=None, primary_key=True)
    order_id: int = Field(foreign_key="order.id", index=True)
    product_id: int = Field(foreign_key="product.id", index=True)
    quantity: int = Field(gt=0)
    # Snapshot the sale price so later catalog price changes don't rewrite history.
    unit_price: Decimal = Field(gt=0, sa_column=Column(Numeric(12, 2), nullable=False))

    order: "Order" = Relationship(back_populates="items")
    product: "Product" = Relationship(back_populates="order_items")
    serialized_items: list["SerializedItem"] = Relationship(back_populates="order_item")


class OrderStatusHistory(SQLModel, table=True):
    __tablename__ = "order_status_history"

    id: int | None = Field(default=None, primary_key=True)
    order_id: int = Field(foreign_key="order.id", index=True)
    status: OrderStatusEnum
    changed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    changed_by_staff_id: int | None = Field(default=None, foreign_key="shop_staff.id")

    order: "Order" = Relationship(back_populates="status_history")
