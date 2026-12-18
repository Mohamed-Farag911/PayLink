from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.enums import PaymentStatus, RefundStatus
from app.domain.money import money
from app.models import Account, Payment, RefundRequest, Wallet
from app.services.ledger import append_ledger, write_audit
from app.services.outbox import enqueue_event


def request_refund(
    db: Session, payment_id: str, requested_by: str, reason: str
) -> RefundRequest:
    payment = db.scalar(
        select(Payment).where(Payment.id == payment_id).with_for_update()
    )
    if not payment:
        raise ValueError("Payment not found")
    approved = db.scalar(
        select(RefundRequest).where(
            RefundRequest.payment_id == payment_id,
            RefundRequest.status == RefundStatus.APPROVED.value,
        )
    )
    if approved:
        raise ValueError("This completed payment already has an approved refund")
    if payment.status != PaymentStatus.COMPLETED.value:
        raise ValueError(
            "Only a completed payment can have a post-completion refund request"
        )
    existing = db.scalar(
        select(RefundRequest).where(
            RefundRequest.payment_id == payment_id,
            RefundRequest.status == RefundStatus.PENDING.value,
        )
    )
    if existing:
        return existing
    row = RefundRequest(payment_id=payment_id, requested_by=requested_by, reason=reason)
    db.add(row)
    db.flush()
    write_audit(
        db,
        action="REFUND_REQUESTED",
        entity_type="RefundRequest",
        entity_id=row.id,
        actor_id=requested_by,
        actor_role="CUSTOMER",
        reason=reason,
    )
    db.commit()
    db.refresh(row)
    return row


def approve_refund(db: Session, refund_id: str, approved_by: str) -> RefundRequest:
    refund = db.scalar(
        select(RefundRequest).where(RefundRequest.id == refund_id).with_for_update()
    )
    if not refund or refund.status != RefundStatus.PENDING.value:
        raise ValueError("Pending refund request not found")
    payment = db.scalar(
        select(Payment).where(Payment.id == refund.payment_id).with_for_update()
    )
    approved = db.scalar(
        select(RefundRequest).where(
            RefundRequest.payment_id == payment.id,
            RefundRequest.status == RefundStatus.APPROVED.value,
        )
    )
    if approved:
        raise ValueError("This completed payment already has an approved refund")
    wallet = db.scalar(
        select(Wallet)
        .where(Wallet.account_id == payment.payer_account_id)
        .with_for_update()
    )
    append_ledger(
        db,
        wallet,
        entry_type="COMPLETED_PAYMENT_REFUND",
        amount=payment.total_amount,
        available_delta=money(payment.total_amount),
        held_delta=Decimal("0.00"),
        reference=f"REFUND-{refund.id}",
        description="Compensating credit for approved completed-payment refund",
        payment_id=payment.id,
    )
    refund.status = RefundStatus.APPROVED.value
    refund.approved_by = approved_by
    refund.decided_at = datetime.now(timezone.utc)
    # Completed is a terminal payment state; this operation does not alter
    # Payment.status.
    write_audit(
        db,
        action="COMPLETED_PAYMENT_REFUND_APPROVED",
        entity_type="RefundRequest",
        entity_id=refund.id,
        actor_id=approved_by,
        actor_role="SUPPORT",
        reason=refund.reason,
    )
    account = db.get(Account, payment.payer_account_id)
    enqueue_event(
        db,
        "payment.status.changed",
        {
            "payment_id": payment.id,
            "payment_reference": payment.payment_reference,
            "account_id": payment.payer_account_id,
            "phone_number": account.phone_number if account else "",
            "status": "REFUND_APPROVED",
            "total_amount": str(payment.total_amount),
            "biller_code": payment.biller_code,
        },
    )
    db.commit()
    db.refresh(refund)
    return refund


def reject_refund(
    db: Session, refund_id: str, approved_by: str, reason: str
) -> RefundRequest:
    refund = db.scalar(
        select(RefundRequest).where(RefundRequest.id == refund_id).with_for_update()
    )
    if not refund or refund.status != RefundStatus.PENDING.value:
        raise ValueError("Pending refund request not found")
    refund.status = RefundStatus.REJECTED.value
    refund.approved_by = approved_by
    refund.decided_at = datetime.now(timezone.utc)
    write_audit(
        db,
        action="COMPLETED_PAYMENT_REFUND_REJECTED",
        entity_type="RefundRequest",
        entity_id=refund.id,
        actor_id=approved_by,
        actor_role="SUPPORT",
        reason=reason,
    )
    db.commit()
    db.refresh(refund)
    return refund
