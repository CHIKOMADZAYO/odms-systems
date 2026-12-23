import asyncio
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI

from .database import async_session_factory
from .routers import auth, dashboard, payments, rider, webhooks
from .services.payment import PaymentService
from .services.security import register_middleware

payment_service = PaymentService()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    worker = asyncio.create_task(
        payment_service.run_outbox_worker(async_session_factory),
        name="payment-outbox-worker",
    )
    try:
        yield
    finally:
        worker.cancel()
        try:
            await worker
        except asyncio.CancelledError:
            pass


def create_app() -> FastAPI:
    application = FastAPI(title="Mombasa ODMS", lifespan=lifespan)
    register_middleware(application)
    application.include_router(auth.router)
    application.include_router(dashboard.router)
    application.include_router(payments.router)
    application.include_router(rider.router)
    application.include_router(webhooks.router)
    return application


app = create_app()
