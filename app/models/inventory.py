from __future__ import annotations

from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Column, Numeric, UniqueConstraint
from sqlmodel import Field, Relationship, SQLModel

if TYPE_CHECKING:
    from .order import OrderItem
    from .shop import Shop


class SerializedItemStatus(str, Enum):
    AVAILABLE = "available"
    RESERVED = "reserved"
    SOLD = "sold"
    RETURNED = "returned"


class Product(SQLModel, table=True):
    __tablename__ = "product"
    __table_args__ = (UniqueConstraint("shop_id", "sku", name="uq_product_shop_sku"),)

    id: int | None = Field(default=None, primary_key=True)
    shop_id: int = Field(foreign_key="shop.id", index=True)
    sku: str = Field(max_length=100)
    product_name: str = Field(max_length=200, index=True)
    product_description: str | None = None
    image_url: str | None = Field(default=None, max_length=2048)
    unit_price: Decimal = Field(gt=0, sa_column=Column(Numeric(12, 2), nullable=False))
    tracks_imei: bool = Field(default=False)
    is_active: bool = Field(default=True)

    shop: "Shop" = Relationship(back_populates="products")
    inventory: Optional["Inventory"] = Relationship(back_populates="product")
    serialized_items: list["SerializedItem"] = Relationship(back_populates="product")
    order_items: list["OrderItem"] = Relationship(back_populates="product")


class Inventory(SQLModel, table=True):
    __tablename__ = "inventory"

    id: int | None = Field(default=None, primary_key=True)
    product_id: int = Field(foreign_key="product.id", unique=True, index=True)
    quantity_on_hand: int = Field(default=0, ge=0)

    product: "Product" = Relationship(back_populates="inventory")


class SerializedItem(SQLModel, table=True):
    __tablename__ = "serialized_item"

    id: int | None = Field(default=None, primary_key=True)
    product_id: int = Field(foreign_key="product.id", index=True)
    imei: str = Field(index=True, unique=True, min_length=14, max_length=17)
    status: SerializedItemStatus = Field(default=SerializedItemStatus.AVAILABLE)
    order_item_id: int | None = Field(default=None, foreign_key="order_item.id", index=True)

    product: "Product" = Relationship(back_populates="serialized_items")
    order_item: Optional["OrderItem"] = Relationship(back_populates="serialized_items")
