from app.services.notifications import NotificationService


class SMSNotificationService(NotificationService):
    async def send_notification(self, receiver: str, message: str) -> None:
        await self.send_sms(receiver, message)
