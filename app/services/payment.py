import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException, status
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.order import Order, OrderItem, OrderStatusEnum
from app.models.payment import Payment, PaymentMethodEnum, PaymentStatusEnum
from app.models.payment_event import PaymentEvent, PaymentOutbox, PaymentOutboxStatus
from app.models.shop import Shop, ShopStaff
from app.models.users import User, UserRoleEnum
from app.services.daraja import DarajaAPIError, DarajaClient, DarajaIndeterminateError

logger = logging.getLogger(__name__)


class PaymentService:
    @staticmethod
    async def _ensure_order_access(order: Order, user: User, session: AsyncSession) -> None:
        if user.role == UserRoleEnum.ADMIN or order.customer_id == user.id:
            return
        shop = await session.get(Shop, order.shop_id)
        if shop is not None and shop.owner_id == user.id:
            return
        result = await session.exec(
            select(ShopStaff).where(
                ShopStaff.shop_id == order.shop_id,
                ShopStaff.user_id == user.id,
                ShopStaff.is_active.is_(True),
            )
        )
        if result.first() is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have access to this order",
            )

    @staticmethod
    def _add_event(
        session: AsyncSession,
        payment: Payment,
        event_type: str,
        source: str,
        previous_status: PaymentStatusEnum | None,
        new_status: PaymentStatusEnum | None,
        note: str | None = None,
    ) -> None:
        session.add(
            PaymentEvent(
                payment_id=payment.id,
                event_type=event_type,
                source=source,
                previous_status=previous_status.value if previous_status else None,
                new_status=new_status.value if new_status else None,
                note=note,
            )
        )

    async def start_mpesa_payment(
        self,
        order_id: int,
        phone_number: str,
        user: User,
        session: AsyncSession,
    ) -> Payment:
        try:
            normalized_phone = DarajaClient.normalize_phone_number(phone_number)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        order = await session.get(Order, order_id)
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")
        await self._ensure_order_access(order, user, session)
        if order.status == OrderStatusEnum.CANCELLED:
            raise HTTPException(status_code=409, detail="Cancelled orders cannot be paid")

        existing = await session.exec(select(Payment).where(Payment.order_id == order_id))
        order_payments = existing.all()
        if any(payment.status == PaymentStatusEnum.SUCCEEDED for payment in order_payments):
            raise HTTPException(status_code=409, detail="This order has already been paid")
        if any(payment.status == PaymentStatusEnum.PENDING for payment in order_payments):
            raise HTTPException(
                status_code=409,
                detail="A payment attempt for this order is already pending",
            )

        items_result = await session.exec(
            select(OrderItem).where(OrderItem.order_id == order_id)
        )
        items = items_result.all()
        if not items:
            raise HTTPException(status_code=409, detail="An order without items cannot be paid")
        amount = sum(
            (Decimal(item.unit_price) * item.quantity for item in items),
            start=Decimal("0.00"),
        )
        try:
            DarajaClient.normalize_amount(amount)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        payment = Payment(
            order_id=order_id,
            amount=amount,
            payment_method=PaymentMethodEnum.MPESA,
            status=PaymentStatusEnum.PENDING,
            phone_number=normalized_phone,
        )
        session.add(payment)
        try:
            await session.flush()
            session.add(
                PaymentOutbox(payment_id=payment.id, status=PaymentOutboxStatus.PENDING)
            )
            self._add_event(
                session,
                payment,
                event_type="payment_created",
                source="api",
                previous_status=None,
                new_status=PaymentStatusEnum.PENDING,
            )
            await session.commit()
            await session.refresh(payment)
        except IntegrityError as exc:
            await session.rollback()
            raise HTTPException(
                status_code=409,
                detail="A payment attempt for this order is already active",
            ) from exc
        return payment

    async def get_payment(
        self, payment_id: int, user: User, session: AsyncSession
    ) -> Payment:
        payment = await session.get(Payment, payment_id)
        if payment is None:
            raise HTTPException(status_code=404, detail="Payment not found")
        order = await session.get(Order, payment.order_id)
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")
        await self._ensure_order_access(order, user, session)
        return payment

    async def reconcile_payment(
        self,
        payment_id: int,
        user: User,
        session: AsyncSession,
        daraja: DarajaClient,
    ) -> Payment:
        payment = await self.get_payment(payment_id, user, session)
        if payment.status != PaymentStatusEnum.PENDING:
            return payment
        if not payment.provider_request_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="M-Pesa did not return a checkout ID; contact support before retrying",
            )
        try:
            result_code = await daraja.query_stk_status(payment.provider_request_id)
        except DarajaAPIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Could not retrieve the current M-Pesa payment status",
            ) from exc
        if result_code is None:
            return payment

        await session.refresh(payment)
        if payment.status == PaymentStatusEnum.PENDING:
            previous_status = payment.status
            payment.status = (
                PaymentStatusEnum.SUCCEEDED if result_code == 0 else PaymentStatusEnum.FAILED
            )
            session.add(payment)
            self._add_event(
                session,
                payment,
                event_type="provider_status_reconciled",
                source="daraja_query",
                previous_status=previous_status,
                new_status=payment.status,
            )
            await session.commit()
            await session.refresh(payment)
        return payment

    async def process_mpesa_callback(
        self,
        payload: dict,
        session: AsyncSession,
        daraja: DarajaClient,
    ) -> dict[str, int | str]:
        body = payload.get("Body")
        callback = body.get("stkCallback") if isinstance(body, dict) else None
        if not isinstance(callback, dict):
            raise HTTPException(status_code=400, detail="Invalid STK callback body")
        checkout_id = callback.get("CheckoutRequestID")
        if not isinstance(checkout_id, str) or not checkout_id:
            raise HTTPException(status_code=400, detail="Missing CheckoutRequestID")

        result = await session.exec(
            select(Payment).where(Payment.provider_request_id == checkout_id)
        )
        payment = result.first()
        if payment is None:
            logger.warning("Received callback before checkout id %s was saved", checkout_id)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Payment dispatch is still being recorded; retry this callback",
            )
        if payment.status in (PaymentStatusEnum.SUCCEEDED, PaymentStatusEnum.REFUNDED):
            return {"ResultCode": 0, "ResultDesc": "Callback already processed"}

        result_value = callback.get("ResultCode")
        if (
            isinstance(result_value, bool)
            or not isinstance(result_value, (int, str))
            or not str(result_value).isdigit()
        ):
            raise HTTPException(status_code=400, detail="Invalid callback ResultCode")
        callback_result = int(result_value)
        values: dict[str, object] = {}
        if callback_result == 0:
            metadata = callback.get("CallbackMetadata")
            items = metadata.get("Item") if isinstance(metadata, dict) else None
            if not isinstance(items, list):
                raise HTTPException(status_code=400, detail="Invalid callback metadata")
            values = {
                item.get("Name"): item.get("Value")
                for item in items
                if isinstance(item, dict) and isinstance(item.get("Name"), str)
            }
            receipt = values.get("MpesaReceiptNumber")
            callback_amount = values.get("Amount")
            if not receipt or callback_amount is None:
                raise HTTPException(status_code=400, detail="Callback is missing payment details")
            try:
                received_amount = Decimal(str(callback_amount))
            except (InvalidOperation, ValueError) as exc:
                raise HTTPException(status_code=400, detail="Invalid callback amount") from exc
            if received_amount != Decimal(payment.amount):
                raise HTTPException(status_code=400, detail="Callback amount does not match payment")
            callback_phone = values.get("PhoneNumber")
            if payment.phone_number:
                if callback_phone is None:
                    raise HTTPException(status_code=400, detail="Callback is missing the payment phone")
                try:
                    expected_phone = DarajaClient.normalize_phone_number(payment.phone_number)
                    received_phone = DarajaClient.normalize_phone_number(str(callback_phone))
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail="Invalid callback phone number") from exc
                if expected_phone != received_phone:
                    raise HTTPException(status_code=400, detail="Callback phone does not match payment")

        try:
            verified_result = await daraja.query_stk_status(checkout_id)
        except DarajaAPIError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="M-Pesa payment verification is temporarily unavailable",
            ) from exc
        if verified_result is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="M-Pesa has not finalized this payment yet",
            )
        if verified_result != callback_result:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Callback result does not match Daraja payment status",
            )

        await session.refresh(payment)
        if payment.status in (PaymentStatusEnum.SUCCEEDED, PaymentStatusEnum.REFUNDED):
            return {"ResultCode": 0, "ResultDesc": "Callback already processed"}
        previous_status = payment.status
        payment.status = (
            PaymentStatusEnum.SUCCEEDED if callback_result == 0 else PaymentStatusEnum.FAILED
        )
        if callback_result == 0:
            payment.provider_receipt_number = str(values["MpesaReceiptNumber"])
        session.add(payment)
        self._add_event(
            session,
            payment,
            event_type="provider_callback_processed",
            source="daraja_callback",
            previous_status=previous_status,
            new_status=payment.status,
        )
        await session.commit()
        return {"ResultCode": 0, "ResultDesc": "Payment status verified"}

    async def dispatch_outbox_item(
        self,
        outbox_id: int,
        session_factory: async_sessionmaker[AsyncSession],
        daraja_factory: Callable[[], DarajaClient] = DarajaClient,
    ) -> None:
        try:
            daraja = daraja_factory()
        except ValueError:
            # Configuration may be supplied after startup. Leave the command queued.
            return

        async with session_factory() as session:
            claim = await session.exec(
                update(PaymentOutbox)
                .where(
                    PaymentOutbox.id == outbox_id,
                    PaymentOutbox.status == PaymentOutboxStatus.PENDING,
                )
                .values(
                    status=PaymentOutboxStatus.PROCESSING,
                    attempt_count=PaymentOutbox.attempt_count + 1,
                    claimed_at=datetime.now(timezone.utc),
                )
            )
            if claim.rowcount != 1:
                await session.rollback()
                return
            await session.commit()
            outbox = await session.get(PaymentOutbox, outbox_id)
            payment = await session.get(Payment, outbox.payment_id)
            if payment is None:
                outbox.status = PaymentOutboxStatus.FAILED
                outbox.last_error = "Payment record is missing"
                outbox.finished_at = datetime.now(timezone.utc)
                await session.commit()
                return

            try:
                response = await daraja.initiate_payment_for_record(payment)
            except DarajaIndeterminateError as exc:
                outbox.status = PaymentOutboxStatus.INDETERMINATE
                outbox.last_error = str(exc)[:500]
                outbox.finished_at = datetime.now(timezone.utc)
                self._add_event(
                    session,
                    payment,
                    "dispatch_indeterminate",
                    "outbox",
                    payment.status,
                    payment.status,
                    str(exc)[:500],
                )
                await session.commit()
                return
            except (DarajaAPIError, ValueError) as exc:
                previous_status = payment.status
                payment.status = PaymentStatusEnum.FAILED
                outbox.status = PaymentOutboxStatus.FAILED
                outbox.last_error = str(exc)[:500]
                outbox.finished_at = datetime.now(timezone.utc)
                session.add(payment)
                self._add_event(
                    session,
                    payment,
                    "dispatch_failed",
                    "outbox",
                    previous_status,
                    payment.status,
                    str(exc)[:500],
                )
                await session.commit()
                return
            except Exception as exc:
                # An unexpected exception may happen after Daraja accepted the
                # request. Keep the payment pending and block an unsafe retry.
                await session.rollback()
                await self._mark_indeterminate(
                    outbox_id,
                    session_factory,
                    f"Unexpected error while dispatching payment: {exc}",
                )
                logger.exception("Unexpected payment dispatch failure for outbox %s", outbox_id)
                return

            previous_status = payment.status
            payment.provider_request_id = response["CheckoutRequestID"]
            outbox.status = PaymentOutboxStatus.DISPATCHED
            outbox.finished_at = datetime.now(timezone.utc)
            session.add(payment)
            self._add_event(
                session,
                payment,
                "stk_push_dispatched",
                "outbox",
                previous_status,
                payment.status,
            )
            try:
                await session.commit()
            except IntegrityError:
                await session.rollback()
                await self._mark_indeterminate(
                    outbox_id,
                    session_factory,
                    "Daraja accepted the request but local persistence failed",
                )

    async def _mark_indeterminate(
        self,
        outbox_id: int,
        session_factory: async_sessionmaker[AsyncSession],
        reason: str,
    ) -> None:
        async with session_factory() as session:
            outbox = await session.get(PaymentOutbox, outbox_id)
            if outbox is None or outbox.status != PaymentOutboxStatus.PROCESSING:
                return
            outbox.status = PaymentOutboxStatus.INDETERMINATE
            outbox.last_error = reason[:500]
            outbox.finished_at = datetime.now(timezone.utc)
            payment = await session.get(Payment, outbox.payment_id)
            if payment is not None:
                self._add_event(
                    session,
                    payment,
                    "dispatch_indeterminate",
                    "outbox",
                    payment.status,
                    payment.status,
                    reason[:500],
                )
            session.add(outbox)
            await session.commit()

    async def recover_interrupted_dispatches(
        self, session_factory: async_sessionmaker[AsyncSession]
    ) -> None:
        async with session_factory() as session:
            result = await session.exec(
                select(PaymentOutbox).where(
                    PaymentOutbox.status == PaymentOutboxStatus.PROCESSING
                )
            )
            for outbox in result.all():
                outbox.status = PaymentOutboxStatus.INDETERMINATE
                outbox.finished_at = datetime.now(timezone.utc)
                outbox.last_error = "Worker stopped before recording the Daraja result"
                payment = await session.get(Payment, outbox.payment_id)
                if payment is not None:
                    self._add_event(
                        session,
                        payment,
                        "dispatch_indeterminate",
                        "recovery",
                        payment.status,
                        payment.status,
                        outbox.last_error,
                    )
                session.add(outbox)
            await session.commit()

    async def run_outbox_worker(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        poll_seconds: float = 1.0,
    ) -> None:
        await self.recover_interrupted_dispatches(session_factory)
        while True:
            try:
                async with session_factory() as session:
                    result = await session.exec(
                        select(PaymentOutbox.id)
                        .where(PaymentOutbox.status == PaymentOutboxStatus.PENDING)
                        .order_by(PaymentOutbox.created_at)
                        .limit(20)
                    )
                    outbox_ids = result.all()
                for outbox_id in outbox_ids:
                    try:
                        await self.dispatch_outbox_item(outbox_id, session_factory)
                    except Exception:
                        logger.exception("Payment outbox item %s failed unexpectedly", outbox_id)
            except Exception:
                logger.exception("Payment outbox poll failed")
            await asyncio.sleep(poll_seconds)


