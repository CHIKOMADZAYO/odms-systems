from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import Session

from app.database import get_session
from app.models.users import User
from app.routers.auth import get_current_user
from app.schema.payment import PaymentCreate, PaymentRead
from app.services.daraja import DarajaClient
from app.services.payment import PaymentService

router = APIRouter(prefix="/payments", tags=["Payments"])
payment_service = PaymentService()


@router.post("/mpesa", response_model=PaymentRead, status_code=status.HTTP_202_ACCEPTED)
async def start_mpesa_payment(
    request: PaymentCreate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> PaymentRead:
    try:
        daraja = DarajaClient()
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="M-Pesa payments are not configured",
        ) from exc

    payment = await payment_service.start_mpesa_payment(
        order_id=request.order_id,
        phone_number=request.phone_number,
        user=current_user,
        session=session,
        daraja=daraja,
    )
    return PaymentRead.model_validate(payment)


@router.get("/{payment_id}", response_model=PaymentRead)
def get_payment_status(
    payment_id: int,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> PaymentRead:
    payment = payment_service.get_payment(payment_id, current_user, session)
    return PaymentRead.model_validate(payment)
