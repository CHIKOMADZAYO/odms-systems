"""Daraja STK Push client."""

import base64
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit
import httpx
from sqlmodel.ext.asyncio.session import AsyncSession

from app.models.payment import Payment, PaymentMethodEnum, PaymentStatusEnum
from app.config import settings


class DarajaAPIError(RuntimeError):
    """Raised when Safaricom rejects or cannot complete an API request."""


class DarajaIndeterminateError(DarajaAPIError):
    """Raised when a request outcome is unknown and may have reached Safaricom."""


class DarajaClient:
    REQUEST_TIMEOUT_SECONDS = 15.0
    EAST_AFRICA_TIME = timezone(timedelta(hours=3))

    def __init__(self) -> None:
        self.consumer_key = settings.daraja_consumer_key
        self.consumer_secret = settings.daraja_consumer_secret
        self.passkey = settings.daraja_passkey
        self.shortcode = settings.daraja_shortcode
        self.callback_url = settings.daraja_callback_url.strip()
        self.transaction_type = settings.daraja_transaction_type
        self.base_url = (
            "https://sandbox.safaricom.co.ke"
            if settings.daraja_environment == "sandbox"
            else "https://api.safaricom.co.ke"
        )

        missing = [
            name
            for name, value in (
                ("DARAJA_CONSUMER_KEY", self.consumer_key),
                ("DARAJA_CONSUMER_SECRET", self.consumer_secret),
                ("DARAJA_PASSKEY", self.passkey),
                ("DARAJA_SHORTCODE", self.shortcode),
                ("DARAJA_CALLBACK_URL", self.callback_url),
            )
            if not value
        ]
        if missing:
            raise ValueError("Missing Daraja settings: " + ", ".join(missing))

        callback = urlsplit(self.callback_url)
        if callback.scheme != "https" or not callback.netloc:
            raise ValueError("DARAJA_CALLBACK_URL must be a public HTTPS URL")

    @classmethod
    def get_timestamp(cls) -> str:
        """Return the Daraja timestamp in East Africa Time."""
        return datetime.now(cls.EAST_AFRICA_TIME).strftime("%Y%m%d%H%M%S")

    def generate_password(self, timestamp: str) -> str:
        """Build the STK password using the exact timestamp sent in the request."""
        raw = f"{self.shortcode}{self.passkey}{timestamp}".encode("ascii")
        return base64.b64encode(raw).decode("ascii")

    @staticmethod
    def normalize_phone_number(phone_number: str) -> str:
        digits = re.sub(r"\D", "", phone_number)
        if len(digits) == 10 and digits.startswith(("07", "01")):
            digits = "254" + digits[1:]
        elif len(digits) == 9 and digits.startswith(("7", "1")):
            digits = "254" + digits

        if not re.fullmatch(r"254[17]\d{8}", digits):
            raise ValueError("Phone number must be a valid Kenyan M-Pesa number")
        return digits

    @staticmethod
    def normalize_amount(amount: Decimal | int | str) -> int:
        try:
            value = Decimal(str(amount))
        except (InvalidOperation, ValueError) as exc:
            raise ValueError("Amount must be a valid KES amount") from exc

        if not value.is_finite() or value <= 0 or value != value.to_integral_value():
            raise ValueError("STK Push amount must be a positive whole number of KES")
        return int(value)

    async def _request_json(self, method: str, url: str, **kwargs) -> dict:
        try:
            async with httpx.AsyncClient(
                timeout=self.REQUEST_TIMEOUT_SECONDS
            ) as client:
                response = await client.request(method, url, **kwargs)
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise DarajaIndeterminateError("Daraja request timed out") from exc
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:1000]
            raise DarajaAPIError(
                f"Daraja returned HTTP {exc.response.status_code}: {detail}"
            ) from exc
        except httpx.RequestError as exc:
            raise DarajaIndeterminateError("Could not confirm whether Daraja received the request") from exc

        try:
            payload = response.json()
        except ValueError as exc:
            raise DarajaAPIError("Daraja returned invalid JSON") from exc
        if not isinstance(payload, dict):
            raise DarajaAPIError("Daraja returned an unexpected response")
        return payload

    async def get_access_token(self) -> str:
        url = f"{self.base_url}/oauth/v1/generate?grant_type=client_credentials"
        payload = await self._request_json(
            "GET",
            url,
            auth=(self.consumer_key, self.consumer_secret),
        )
        token = payload.get("access_token")
        if not isinstance(token, str) or not token:
            raise DarajaAPIError("Daraja response did not include an access token")
        return token

    async def initiate_stk_push(
        self,
        phone_number: str,
        amount: Decimal | int | str,
        account_reference: str,
        transaction_desc: str = "Order payment",
    ) -> dict:
        normalized_phone = self.normalize_phone_number(phone_number)
        normalized_amount = self.normalize_amount(amount)
        reference = re.sub(r"[^A-Za-z0-9]", "", account_reference)[:12]
        if not reference:
            raise ValueError("Account reference must contain letters or numbers")
        description = transaction_desc.strip()
        if not description:
            raise ValueError("Transaction description is required")

        access_token = await self.get_access_token()
        timestamp = self.get_timestamp()
        payload = {
            "BusinessShortCode": self.shortcode,
            "Password": self.generate_password(timestamp),
            "Timestamp": timestamp,
            "TransactionType": self.transaction_type,
            "Amount": normalized_amount,
            "PartyA": normalized_phone,
            "PartyB": self.shortcode,
            "PhoneNumber": normalized_phone,
            "CallBackURL": self.callback_url,
            "AccountReference": reference,
            "TransactionDesc": description[:20],
        }
        response = await self._request_json(
            "POST",
            f"{self.base_url}/mpesa/stkpush/v1/processrequest",
            headers={"Authorization": f"Bearer {access_token}"},
            json=payload,
        )

        if str(response.get("ResponseCode")) != "0":
            reason = response.get("ResponseDescription") or response.get("errorMessage")
            raise DarajaAPIError(f"Daraja rejected STK Push: {reason or 'unknown error'}")
        if not response.get("CheckoutRequestID"):
            raise DarajaAPIError("Daraja accepted STK Push without a CheckoutRequestID")
        return response

    async def query_stk_status(self, checkout_request_id: str) -> int | None:
        """Ask Daraja for the current result code of an STK request."""
        if not checkout_request_id:
            raise ValueError("Checkout request ID is required")
        access_token = await self.get_access_token()
        timestamp = self.get_timestamp()
        payload = {
            "BusinessShortCode": self.shortcode,
            "Password": self.generate_password(timestamp),
            "Timestamp": timestamp,
            "CheckoutRequestID": checkout_request_id,
        }
        response = await self._request_json(
            "POST",
            f"{self.base_url}/mpesa/stkpushquery/v1/query",
            headers={"Authorization": f"Bearer {access_token}"},
            json=payload,
        )
        if str(response.get("ResponseCode")) != "0":
            reason = response.get("ResponseDescription") or response.get("errorMessage")
            raise DarajaAPIError(f"Daraja rejected STK query: {reason or 'unknown error'}")
        result_code = response.get("ResultCode")
        if result_code is None:
            return None
        try:
            return int(result_code)
        except (TypeError, ValueError) as exc:
            raise DarajaAPIError("Daraja returned an invalid STK query result") from exc
    async def initiate_payment_for_record(self, payment: Payment) -> dict:
        """Send STK Push details for a persisted pending payment."""
        if payment.id is None:
            raise ValueError("Save the pending payment before starting STK Push")
        if payment.status != PaymentStatusEnum.PENDING:
            raise ValueError("Only pending payments can start STK Push")
        if payment.payment_method != PaymentMethodEnum.MPESA:
            raise ValueError("Payment must use the M-Pesa method")
        if not payment.phone_number:
            raise ValueError("Payment has no customer phone number")

        return await self.initiate_stk_push(
            phone_number=payment.phone_number,
            amount=payment.amount,
            account_reference=f"ODMS{payment.order_id}",
            transaction_desc="Order payment",
        )
