from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.database import get_async_session
from app.dependencies import get_current_user
from app.models.notification import NotificationOutbox
from app.models.order import Order, OrderStatusEnum, OrderStatusHistory
from app.models.shop import Shop, ShopStaff
from app.models.users import User, UserRoleEnum
from app.schema.order import OrderStatusRead, OrderStatusUpdate
from app.services.daraja import DarajaClient

router = APIRouter(prefix="/orders", tags=["Orders"])

_ALLOWED_NEXT = {
    OrderStatusEnum.PENDING: {OrderStatusEnum.PROCESSING, OrderStatusEnum.CANCELLED},
    OrderStatusEnum.PROCESSING: {OrderStatusEnum.READY, OrderStatusEnum.CANCELLED},
    OrderStatusEnum.READY: {OrderStatusEnum.SHIPPED, OrderStatusEnum.DELIVERED},
    OrderStatusEnum.SHIPPED: {OrderStatusEnum.DELIVERED},
    OrderStatusEnum.DELIVERED: set(),
    OrderStatusEnum.CANCELLED: set(),
}


@router.patch("/{order_id}/status", response_model=OrderStatusRead)
async def update_order_status(
    order_id: int,
    request: OrderStatusUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
) -> OrderStatusRead:
    order = await session.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    if user.role != UserRoleEnum.ADMIN:
        shop = await session.get(Shop, order.shop_id)
        staff_result = await session.exec(
            select(ShopStaff).where(
                ShopStaff.shop_id == order.shop_id,
                ShopStaff.user_id == user.id,
                ShopStaff.is_active.is_(True),
            )
        )
        if shop is None or (shop.owner_id != user.id and staff_result.first() is None):
            raise HTTPException(status_code=403, detail="Only shop staff can update order status")

    previous = order.status
    next_status = request.status
    if next_status == previous:
        return OrderStatusRead(id=order.id, status=order.status)
    if next_status not in _ALLOWED_NEXT[previous]:
        raise HTTPException(
            status_code=409,
            detail=f"Order cannot move from {previous.value} to {next_status.value}",
        )

    order.status = next_status
    session.add(order)
    session.add(OrderStatusHistory(order_id=order.id, status=next_status))
    phone = order.customer_phone
    if phone:
        try:
            phone = DarajaClient.normalize_phone_number(phone)
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail="Order has an invalid customer phone number",
            ) from exc
        labels = {
            OrderStatusEnum.PROCESSING: "accepted and is being prepared",
            OrderStatusEnum.READY: "ready for pickup",
            OrderStatusEnum.SHIPPED: "on its way",
            OrderStatusEnum.DELIVERED: "delivered",
            OrderStatusEnum.CANCELLED: "cancelled",
        }
        message = f"Order #{order.id} {labels[next_status]}."
        session.add(
            NotificationOutbox(
                event_key=f"order:{order.id}:status:{next_status.value}",
                event_type=f"order_{next_status.value}",
                recipient=phone,
                message=message,
            )
        )
    await session.commit()
    await session.refresh(order)
    return OrderStatusRead(id=order.id, status=order.status)
