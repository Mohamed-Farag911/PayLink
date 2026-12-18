from __future__ import annotations

import os
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.config import settings
from app.domain.enums import NotificationChannel, NotificationStatus
from app.models import NotificationRecord, ProcessedEvent
from app.services.reconciliation import process_settlement_batch


class NotificationProvider:
    """Local mock provider. Replace with SMS/Push/Email gateway implementations in deployment."""

    def send(self, channel: str, recipient: str, message: str) -> bool:
        return os.getenv("NOTIFICATION_PROVIDER_DOWN", "false").lower() not in {"1", "true", "yes"}


def handle_payment_notification(db: Session, payload: dict, provider: NotificationProvider | None = None, event_id: str | None = None) -> list[NotificationRecord]:
    if event_id and db.get(ProcessedEvent, event_id):
        return []
    provider = provider or NotificationProvider()
    status = payload.get("status", "")
    reference = payload.get("payment_reference", "")
    amount = payload.get("total_amount", "")
    message = f"PayLink payment {reference}: {status}. Total: {amount} EGP."
    records = []
    channels = (NotificationChannel.SMS.value, NotificationChannel.PUSH.value)
    for channel in channels:
        record = NotificationRecord(
            account_id=payload["account_id"],
            payment_id=payload.get("payment_id"),
            channel=channel,
            message=message,
            status=NotificationStatus.PENDING.value,
        )
        db.add(record)
        db.flush()
        # The Student Brief says retry 3 times: initial delivery + 3 retries = 4 attempts.
        max_attempts = settings.notification_retry_limit + 1
        for attempt in range(1, max_attempts + 1):
            record.attempts = attempt
            try:
                delivered = provider.send(channel, payload.get("phone_number", ""), message)
            except Exception as exc:  # provider failures must not roll back the payment
                record.last_error = f"{type(exc).__name__}: {exc}"
                delivered = False
            if delivered:
                record.status = NotificationStatus.SENT.value
                record.sent_at = datetime.now(timezone.utc)
                record.last_error = None
                break
            record.last_error = record.last_error or "Notification provider unavailable"
        else:
            record.status = NotificationStatus.UNDELIVERED.value
        records.append(record)
    if event_id:
        db.add(ProcessedEvent(event_id=event_id, consumer_name="notifications"))
    db.commit()
    return records


def handle_reconciliation_event(db: Session, payload: dict, event_id: str | None = None):
    if event_id and db.get(ProcessedEvent, event_id):
        return None
    report = process_settlement_batch(db, payload["batch_id"])
    if event_id:
        db.add(ProcessedEvent(event_id=event_id, consumer_name="reconciliation"))
        db.commit()
    return report
