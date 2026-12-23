import asyncio
import logging
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.config import settings
from app.models.notification import NotificationOutbox, NotificationStatus

logger = logging.getLogger(__name__)


class NotificationService:
    def __init__(self) -> None:
        if not settings.at_api_key or not settings.at_username:
            raise ValueError("Africa's Talking SMS is not configured")
        host = (
            "https://api.sandbox.africastalking.com"
            if settings.at_environment == "sandbox"
            else "https://api.africastalking.com"
        )
        self.url = f"{host}/version1/messaging"

    async def send_sms(self, recipient: str, message: str) -> None:
        form = {"username": settings.at_username, "to": recipient, "message": message}
        if settings.at_sender_id:
            form["from"] = settings.at_sender_id
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(
                self.url,
                headers={"apiKey": settings.at_api_key, "Accept": "application/json"},
                data=form,
            )
            response.raise_for_status()
            payload = response.json()
        recipients = payload.get("SMSMessageData", {}).get("Recipients", [])
        if not recipients or any(
            int(item.get("statusCode", 0)) not in (100, 101, 102)
            for item in recipients
        ):
            raise RuntimeError("Africa's Talking did not accept the SMS")

    async def dispatch(
        self,
        notification_id: int,
        sessions: async_sessionmaker[AsyncSession],
    ) -> None:
        async with sessions() as session:
            claim = await session.exec(
                update(NotificationOutbox)
                .where(
                    NotificationOutbox.id == notification_id,
                    NotificationOutbox.status == NotificationStatus.PENDING,
                )
                .values(
                    status=NotificationStatus.PROCESSING,
                    attempt_count=NotificationOutbox.attempt_count + 1,
                )
            )
            if claim.rowcount != 1:
                await session.rollback()
                return
            await session.commit()
            item = await session.get(NotificationOutbox, notification_id)
            if item is None:
                return

            try:
                await self.send_sms(item.recipient, item.message)
            except httpx.TimeoutException as exc:
                item.status = NotificationStatus.INDETERMINATE
                item.last_error = str(exc)[:500] or "SMS request timed out"
                item.finished_at = datetime.now(timezone.utc)
            except httpx.HTTPStatusError as exc:
                item.last_error = str(exc)[:500]
                if exc.response.status_code >= 500 and item.attempt_count < 5:
                    item.status = NotificationStatus.PENDING
                    item.next_attempt_at = datetime.now(timezone.utc) + timedelta(
                        seconds=min(2 ** item.attempt_count, 60)
                    )
                else:
                    item.status = NotificationStatus.FAILED
                    item.finished_at = datetime.now(timezone.utc)
            except Exception as exc:
                item.status = NotificationStatus.FAILED
                item.last_error = str(exc)[:500]
                item.finished_at = datetime.now(timezone.utc)
                logger.exception("Order SMS %s failed", notification_id)
            else:
                item.status = NotificationStatus.SENT
                item.finished_at = datetime.now(timezone.utc)
            session.add(item)
            await session.commit()

    async def run_worker(
        self,
        sessions: async_sessionmaker[AsyncSession],
        poll_seconds: float = 1.0,
    ) -> None:
        async with sessions() as session:
            await session.exec(
                update(NotificationOutbox)
                .where(NotificationOutbox.status == NotificationStatus.PROCESSING)
                .values(
                    status=NotificationStatus.INDETERMINATE,
                    finished_at=datetime.now(timezone.utc),
                    last_error="Worker stopped before recording the SMS provider result",
                )
            )
            await session.commit()
        while True:
            try:
                async with sessions() as session:
                    result = await session.exec(
                        select(NotificationOutbox.id)
                        .where(
                            NotificationOutbox.status == NotificationStatus.PENDING,
                            NotificationOutbox.next_attempt_at <= datetime.now(timezone.utc),
                        )
                        .order_by(NotificationOutbox.created_at)
                        .limit(20)
                    )
                    ids = result.all()
                for notification_id in ids:
                    try:
                        await self.dispatch(notification_id, sessions)
                    except Exception:
                        logger.exception("SMS outbox item %s failed", notification_id)
            except Exception:
                logger.exception("SMS outbox poll failed")
            await asyncio.sleep(poll_seconds)
