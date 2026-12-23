from __future__ import annotations

from enum import Enum
from typing import TYPE_CHECKING

from sqlmodel import Field, Relationship, SQLModel

if TYPE_CHECKING:
    from .order import Order
    from .shop import Shop, ShopStaff


class UserRoleEnum(str, Enum):
    ADMIN = "admin"
    CUSTOMER = "customer"
    RIDER = "rider"


class User(SQLModel, table=True):
    __tablename__ = "user"

    id: int | None = Field(default=None, primary_key=True)
    username: str = Field(index=True, unique=True, max_length=150)
    email: str = Field(index=True, unique=True, max_length=254)
    full_name: str | None = Field(default=None, max_length=200)
    # Store only a one-way password hash here, never the submitted password.
    password_hash: str = Field(max_length=255)
    role: UserRoleEnum = Field(default=UserRoleEnum.CUSTOMER)
    is_active: bool = Field(default=True)
    is_superuser: bool = Field(default=False)

    owned_shops: list["Shop"] = Relationship(back_populates="owner")
    staff_memberships: list["ShopStaff"] = Relationship(back_populates="user")
    orders: list["Order"] = Relationship(back_populates="customer")
