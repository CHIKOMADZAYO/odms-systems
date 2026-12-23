import logging
from decimal import Decimal, InvalidOperation
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from app.database import get_session
from app.models.payment import Payment, PaymentStatusEnum
from app.services.daraja import DarajaClient

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post("/api/mpesa/callback")
def mpesa_stk_callback(
    payload: dict[str, Any], session: Session = Depends(get_session)
) -> dict[str, int | str]:
    body = payload.get("Body")
    callback = body.get("stkCallback") if isinstance(body, dict) else None
    if not isinstance(callback, dict):
        raise HTTPException(status_code=400, detail="Invalid STK callback body")

    checkout_id = callback.get("CheckoutRequestID")
    if not isinstance(checkout_id, str) or not checkout_id:
        raise HTTPException(status_code=400, detail="Missing CheckoutRequestID")

    payment = session.exec(
        select(Payment).where(Payment.provider_request_id == checkout_id)
    ).first()
    if payment is None:
        logger.warning("Received callback for unknown checkout id %s", checkout_id)
        return {"ResultCode": 0, "ResultDesc": "Callback received"}

    if payment.status in (PaymentStatusEnum.SUCCEEDED, PaymentStatusEnum.REFUNDED):
        return {"ResultCode": 0, "ResultDesc": "Callback already processed"}

    try:
        result_code = int(callback.get("ResultCode"))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Invalid callback ResultCode") from exc

    if result_code != 0:
        payment.status = PaymentStatusEnum.FAILED
        session.add(payment)
        session.commit()
        return {"ResultCode": 0, "ResultDesc": "Callback received"}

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
        logger.error("Amount mismatch for checkout id %s", checkout_id)
        raise HTTPException(status_code=400, detail="Callback amount does not match payment")

    callback_phone = values.get("PhoneNumber")
    if payment.phone_number and callback_phone is not None:
        try:
            expected_phone = DarajaClient.normalize_phone_number(payment.phone_number)
            received_phone = DarajaClient.normalize_phone_number(str(callback_phone))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid callback phone number") from exc
        if expected_phone != received_phone:
            logger.error("Phone mismatch for checkout id %s", checkout_id)
            raise HTTPException(status_code=400, detail="Callback phone does not match payment")

    payment.status = PaymentStatusEnum.SUCCEEDED
    payment.provider_receipt_number = str(receipt)
    session.add(payment)
    session.commit()
    return {"ResultCode": 0, "ResultDesc": "Payment recorded"}
