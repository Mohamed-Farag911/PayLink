from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.enums import BillerResult, PaymentStatus
from app.integrations.factory import BillerAdapterFactory
from app.models import Biller, BillerService, Payment
from app.services.payments import RETRY_MINUTES, _finish_failure, _finish_success


def retry_due_unknown_payments(db: Session, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    due_ids = db.scalars(
        select(Payment.id)
        .where(
            Payment.status == PaymentStatus.UNKNOWN.value,
            Payment.next_retry_at <= now,
        )
        .limit(100)
    ).all()
    processed = 0
    for payment_id in due_ids:
        payment = db.scalar(
            select(Payment).where(Payment.id == payment_id).with_for_update()
        )
        if (
            not payment
            or payment.status != PaymentStatus.UNKNOWN.value
            or not payment.next_retry_at
        ):
            continue
        retry_at = payment.next_retry_at
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        if retry_at > now:
            continue
        service = db.get(BillerService, payment.service_id)
        biller = db.get(Biller, service.biller_id) if service else None
        if not biller:
            payment.next_retry_at = None
            continue
        adapter = BillerAdapterFactory.create(biller.adapter_key)
        try:
            result = adapter.lookup(payment.payment_reference)
        except Exception as exc:  # isolate provider failures from the batch
            result = None
            payment.last_error = f"Retry transport error: {type(exc).__name__}"
        payment.retry_count += 1
        processed += 1
        if result and result.outcome == BillerResult.SUCCESS:
            payment.external_reference = result.external_reference
            _finish_success(db, payment)
            payment.next_retry_at = None
        elif result and result.outcome == BillerResult.FAILED:
            _finish_failure(
                db,
                payment,
                result.message or "Biller confirmed failure during retry",
            )
            payment.next_retry_at = None
        elif payment.retry_count < len(RETRY_MINUTES):
            payment.next_retry_at = now + timedelta(
                minutes=RETRY_MINUTES[payment.retry_count]
            )
        else:
            # Keep the hold and wait for settlement reconciliation.
            payment.next_retry_at = None
            payment.last_error = payment.last_error or (
                "Three status retries exhausted; waiting for settlement file"
            )
    db.commit()
    return processed
