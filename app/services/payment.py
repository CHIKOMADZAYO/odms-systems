from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.models.order import Order, OrderItem, OrderStatusEnum
from app.models.payment import Payment, PaymentMethodEnum, PaymentStatusEnum
from app.models.shop import Shop, ShopStaff
from app.models.users import User, UserRoleEnum
from app.services.daraja import DarajaAPIError, DarajaClient


class PaymentService:
    @staticmethod
    def _ensure_order_access(order: Order, user: User, session: Session) -> None:
        if user.role == UserRoleEnum.ADMIN or order.customer_id == user.id:
            return

        shop = session.get(Shop, order.shop_id)
        if shop is not None and shop.owner_id == user.id:
            return

        staff_membership = session.exec(
            select(ShopStaff).where(
                ShopStaff.shop_id == order.shop_id,
                ShopStaff.user_id == user.id,
                ShopStaff.is_active.is_(True),
            )
        ).first()
        if staff_membership is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have access to this order",
            )

    async def start_mpesa_payment(
        self,
        order_id: int,
        phone_number: str,
        user: User,
        session: Session,
        daraja: DarajaClient,
    ) -> Payment:
        try:
            normalized_phone = DarajaClient.normalize_phone_number(phone_number)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            ) from exc

        order = session.get(Order, order_id)
        if order is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
        self._ensure_order_access(order, user, session)
        if order.status == OrderStatusEnum.CANCELLED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cancelled orders cannot be paid",
            )

        order_payments = session.exec(
            select(Payment).where(Payment.order_id == order_id)
        ).all()
        if any(payment.status == PaymentStatusEnum.SUCCEEDED for payment in order_payments):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This order has already been paid",
            )
        if any(payment.status == PaymentStatusEnum.PENDING for payment in order_payments):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A payment attempt for this order is already pending",
            )

        items = session.exec(select(OrderItem).where(OrderItem.order_id == order_id)).all()
        if not items:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An order without items cannot be paid",
            )
        amount = sum(
            (Decimal(item.unit_price) * item.quantity for item in items),
            start=Decimal("0.00"),
        )
        try:
            DarajaClient.normalize_amount(amount)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            ) from exc

        payment = Payment(
            order_id=order_id,
            amount=amount,
            payment_method=PaymentMethodEnum.MPESA,
            status=PaymentStatusEnum.PENDING,
            phone_number=normalized_phone,
        )
        session.add(payment)
        session.commit()
        session.refresh(payment)

        try:
            response = await daraja.initiate_payment_for_record(payment, session)
        except (DarajaAPIError, ValueError) as exc:
            payment.status = PaymentStatusEnum.FAILED
            session.add(payment)
            session.commit()
            if isinstance(exc, ValueError):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=str(exc),
                ) from exc
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="M-Pesa could not start the payment request",
            ) from exc
        except IntegrityError as exc:
            session.rollback()
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="M-Pesa returned a duplicate payment request identifier",
            ) from exc
        return payment

    def get_payment(self, payment_id: int, user: User, session: Session) -> Payment:
        payment = session.get(Payment, payment_id)
        if payment is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found")
        order = session.get(Order, payment.order_id)
        if order is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
        self._ensure_order_access(order, user, session)
        return payment
