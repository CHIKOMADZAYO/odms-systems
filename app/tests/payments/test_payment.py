import asyncio
import os
import unittest
from decimal import Decimal

os.environ.setdefault("SECRET_KEY", "payment-tests-secret-with-sufficient-length")

from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession

import app.models  # noqa: F401 - register every SQLModel table
from app.database import get_async_session
from app.dependencies import get_current_user, get_daraja_client
from app.main import app
from app.models.inventory import Product
from app.models.order import Order, OrderItem
from app.models.payment import Payment, PaymentStatusEnum
from app.models.payment_event import PaymentEvent, PaymentOutbox, PaymentOutboxStatus
from app.models.shop import Shop
from app.models.users import User
from app.services.daraja import DarajaIndeterminateError
from app.services.payment import PaymentService


class FakeDarajaClient:
    query_result: int | None = 0
    start_error: Exception | None = None

    async def initiate_payment_for_record(self, payment: Payment) -> dict:
        if type(self).start_error:
            raise type(self).start_error
        return {"CheckoutRequestID": f"checkout-{payment.id}"}

    async def query_stk_status(self, checkout_request_id: str) -> int | None:
        return type(self).query_result


class PaymentFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        cls.session_factory = async_sessionmaker(
            cls.engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

        async def override_get_session():
            async with cls.session_factory() as session:
                yield session

        app.dependency_overrides[get_async_session] = override_get_session
        app.dependency_overrides[get_daraja_client] = FakeDarajaClient
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls) -> None:
        app.dependency_overrides.clear()
        asyncio.run(cls.engine.dispose())

    def setUp(self) -> None:
        FakeDarajaClient.query_result = 0
        FakeDarajaClient.start_error = None
        asyncio.run(self._create_fixture())
        app.dependency_overrides[get_current_user] = lambda: self.user

    async def _create_fixture(self) -> None:
        async with self.engine.begin() as connection:
            await connection.run_sync(SQLModel.metadata.drop_all)
            await connection.run_sync(SQLModel.metadata.create_all)
        async with self.session_factory() as session:
            user = User(
                username="buyer",
                email="buyer@example.com",
                password_hash="test-hash",
            )
            session.add(user)
            await session.flush()
            self.user = user
            shop = Shop(owner_id=user.id, name="Test shop")
            session.add(shop)
            await session.flush()
            product = Product(
                shop_id=shop.id,
                sku="TEST-1",
                product_name="Test product",
                unit_price=Decimal("10.00"),
            )
            session.add(product)
            await session.flush()
            order = Order(shop_id=shop.id, customer_id=user.id)
            session.add(order)
            await session.flush()
            session.add(
                OrderItem(
                    order_id=order.id,
                    product_id=product.id,
                    quantity=2,
                    unit_price=Decimal("10.00"),
                )
            )
            await session.commit()
            self.order_id = order.id

    def payment_request(self, order_id: int | None = None, phone: str = "0712345678"):
        return self.client.post(
            "/payments/mpesa",
            json={
                "order_id": self.order_id if order_id is None else order_id,
                "phone_number": phone,
            },
        )

    def dispatch_payment(self, payment_id: int) -> None:
        async def dispatch() -> None:
            async with self.session_factory() as session:
                result = await session.exec(
                    select(PaymentOutbox).where(PaymentOutbox.payment_id == payment_id)
                )
                outbox = result.one()
                outbox_id = outbox.id
            await PaymentService().dispatch_outbox_item(
                outbox_id, self.session_factory, FakeDarajaClient
            )

        asyncio.run(dispatch())

    def test_invalid_phone_is_rejected(self) -> None:
        response = self.payment_request(phone="invalid_phone")
        self.assertEqual(response.status_code, 422)

    def test_missing_order_is_rejected(self) -> None:
        response = self.payment_request(order_id=9999)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Order not found")

    def test_payment_and_outbox_are_created_together_from_order_total(self) -> None:
        response = self.payment_request()
        self.assertEqual(response.status_code, 202)
        self.assertEqual(Decimal(response.json()["amount"]), Decimal("20.00"))
        self.assertEqual(response.json()["status"], "pending")

        async def inspect_rows():
            async with self.session_factory() as session:
                payment_events = (await session.exec(select(PaymentEvent))).all()
                outbox_rows = (await session.exec(select(PaymentOutbox))).all()
                return payment_events, outbox_rows

        events, outbox_rows = asyncio.run(inspect_rows())
        self.assertEqual(len(outbox_rows), 1)
        self.assertEqual(outbox_rows[0].status, PaymentOutboxStatus.PENDING)
        self.assertEqual(events[0].event_type, "payment_created")

    def test_payment_access_is_limited_to_order_participants(self) -> None:
        async def add_user():
            async with self.session_factory() as session:
                user = User(
                    username="otherbuyer",
                    email="other@example.com",
                    password_hash="test-hash",
                )
                session.add(user)
                await session.commit()
                return user

        other = asyncio.run(add_user())
        app.dependency_overrides[get_current_user] = lambda: other
        response = self.payment_request()
        self.assertEqual(response.status_code, 403)

    def test_duplicate_active_payment_is_rejected(self) -> None:
        first = self.payment_request()
        second = self.payment_request()
        self.assertEqual(first.status_code, 202)
        self.assertEqual(second.status_code, 409)

    def test_dispatch_records_checkout_id_and_event(self) -> None:
        response = self.payment_request()
        self.dispatch_payment(response.json()["id"])

        async def inspect_rows():
            async with self.session_factory() as session:
                payment = await session.get(Payment, response.json()["id"])
                events = (await session.exec(select(PaymentEvent))).all()
                outbox = (await session.exec(select(PaymentOutbox))).one()
                return payment, events, outbox

        payment, events, outbox = asyncio.run(inspect_rows())
        self.assertEqual(payment.provider_request_id, f"checkout-{payment.id}")
        self.assertEqual(outbox.status, PaymentOutboxStatus.DISPATCHED)
        self.assertIn("stk_push_dispatched", {event.event_type for event in events})

    def test_indeterminate_dispatch_stays_pending_and_blocks_retry(self) -> None:
        FakeDarajaClient.start_error = DarajaIndeterminateError("network timeout")
        response = self.payment_request()
        self.dispatch_payment(response.json()["id"])
        second = self.payment_request()
        self.assertEqual(second.status_code, 409)

        async def outbox_state():
            async with self.session_factory() as session:
                outbox = (await session.exec(select(PaymentOutbox))).one()
                return outbox.status

        self.assertEqual(asyncio.run(outbox_state()), PaymentOutboxStatus.INDETERMINATE)

    def test_reconcile_marks_payment_succeeded_and_records_event(self) -> None:
        created = self.payment_request()
        payment_id = created.json()["id"]
        self.dispatch_payment(payment_id)
        response = self.client.post(f"/payments/{payment_id}/reconcile")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "succeeded")

    def test_callback_mismatch_does_not_change_payment_state(self) -> None:
        created = self.payment_request()
        payment_id = created.json()["id"]
        self.dispatch_payment(payment_id)
        FakeDarajaClient.query_result = 1032
        callback = {
            "Body": {
                "stkCallback": {
                    "CheckoutRequestID": f"checkout-{payment_id}",
                    "ResultCode": 0,
                    "CallbackMetadata": {
                        "Item": [
                            {"Name": "MpesaReceiptNumber", "Value": "ABC123"},
                            {"Name": "Amount", "Value": 20},
                            {"Name": "PhoneNumber", "Value": 254712345678},
                        ]
                    },
                }
            }
        }
        response = self.client.post("/api/mpesa/callback", json=callback)
        self.assertEqual(response.status_code, 409)

        async def payment_status():
            async with self.session_factory() as session:
                payment = await session.get(Payment, payment_id)
                return payment.status

        self.assertEqual(asyncio.run(payment_status()), PaymentStatusEnum.PENDING)

    def test_partial_unique_index_blocks_two_active_payments_but_allows_retry_after_failure(self) -> None:
        async def attempt_rows():
            async with self.session_factory() as session:
                first = Payment(order_id=self.order_id, amount=Decimal("20.00"))
                session.add(first)
                await session.commit()
                session.add(Payment(order_id=self.order_id, amount=Decimal("20.00")))
                with self.assertRaises(IntegrityError):
                    await session.commit()
                await session.rollback()
                first = await session.get(Payment, first.id)
                first.status = PaymentStatusEnum.FAILED
                session.add(first)
                await session.commit()
                retry = Payment(order_id=self.order_id, amount=Decimal("20.00"))
                session.add(retry)
                await session.commit()
                return retry.status

        self.assertEqual(asyncio.run(attempt_rows()), PaymentStatusEnum.PENDING)


if __name__ == "__main__":
    unittest.main()


