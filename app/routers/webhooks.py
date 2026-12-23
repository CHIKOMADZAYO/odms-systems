from typing import Any

from fastapi import APIRouter, Depends
from sqlmodel.ext.asyncio.session import AsyncSession

from app.database import get_async_session
from app.dependencies import get_daraja_client
from app.services.daraja import DarajaClient
from app.services.payment import PaymentService

router = APIRouter()
payment_service = PaymentService()


@router.post("/api/mpesa/callback")
async def mpesa_stk_callback(
    payload: dict[str, Any],
    session: AsyncSession = Depends(get_async_session),
    daraja: DarajaClient = Depends(get_daraja_client),
) -> dict[str, int | str]:
    return await payment_service.process_mpesa_callback(payload, session, daraja)
