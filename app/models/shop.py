from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import TYPE_CHECKING

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, Relationship, SQLModel


if TYPE_CHECKING:
    from .inventory import Product
    from .order import Order
    from .users import User


class ShopStaffRole(str, Enum):
    ATTENDANT = "attendant"
    MANAGER = "manager"


class Shop(SQLModel, table=True):
    __tablename__ = "shop"

    id: int | None = Field(default=None, primary_key=True)
    owner_id: int = Field(foreign_key="user.id", index=True)
    name: str = Field(max_length=200)
    phone_number: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=500)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    owner: "User" = Relationship(back_populates="owned_shops")
    staff: list["ShopStaff"] = Relationship(back_populates="shop")
    products: list["Product"] = Relationship(back_populates="shop")
    orders: list["Order"] = Relationship(back_populates="shop")


class ShopStaff(SQLModel, table=True):
    __tablename__ = "shop_staff"
    __table_args__ = (UniqueConstraint("shop_id", "user_id", name="uq_shop_staff_user"),)

    id: int | None = Field(default=None, primary_key=True)
    shop_id: int = Field(foreign_key="shop.id", index=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    role: ShopStaffRole = Field(default=ShopStaffRole.ATTENDANT)
    # Store a slow one-way hash of the 4-digit PIN, never the PIN itself.
    pin_hash: str = Field(max_length=255)
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    shop: Shop = Relationship(back_populates="staff")
    user: User = Relationship(back_populates="staff_memberships")
    orders: list["Order"] = Relationship(back_populates="processed_by")
