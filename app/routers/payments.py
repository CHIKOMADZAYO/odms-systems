from fastapi import APIRouter, Depends, status
from sqlmodel.ext.asyncio.session import AsyncSession

from app.database import get_async_session
from app.dependencies import get_current_user, get_daraja_client
from app.models.payment import PaymentStatusEnum
from app.models.users import User
from app.schema.payment import PaymentCreate, PaymentRead
from app.services.daraja import DarajaClient
from app.services.payment import PaymentService

router = APIRouter(prefix="/payments", tags=["Payments"])
payment_service = PaymentService()


@router.post("/mpesa", response_model=PaymentRead, status_code=status.HTTP_202_ACCEPTED)
async def start_mpesa_payment(
    request: PaymentCreate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
) -> PaymentRead:
    payment = await payment_service.start_mpesa_payment(
        order_id=request.order_id,
        phone_number=request.phone_number,
        user=current_user,
        session=session,
    )
    return PaymentRead.model_validate(payment)


@router.get("/{payment_id}", response_model=PaymentRead)
async def get_payment_status(
    payment_id: int,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
) -> PaymentRead:
    payment = await payment_service.get_payment(payment_id, current_user, session)
    return PaymentRead.model_validate(payment)


@router.post("/{payment_id}/reconcile", response_model=PaymentRead)
async def reconcile_payment_status(
    payment_id: int,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
    daraja: DarajaClient = Depends(get_daraja_client),
) -> PaymentRead:
    payment = await payment_service.reconcile_payment(
        payment_id=payment_id,
        user=current_user,
        session=session,
        daraja=daraja,
    )
    return PaymentRead.model_validate(payment)

