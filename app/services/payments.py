from __future__ import annotations

import hashlib
import json
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from threading import Lock
from uuid import uuid4

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.enums import AccountStatus, AccountType, BillerResult, PaymentStatus
from app.domain.fraud import FraudContext, build_fraud_chain
from app.domain.money import money
from app.domain.payment_state import PaymentStateMachine
from app.integrations.factory import BillerAdapterFactory
from app.models import (
    Account,
    BillerService,
    BillingInquiry,
    Commission,
    IdempotencyRecord,
    LedgerEntry,
    Payment,
    PaymentStatusHistory,
    ProcessedCallback,
    RevenueEntry,
    Wallet,
)
from app.services.ledger import append_ledger, wallet_balances, write_audit
from app.services.outbox import enqueue_event

RETRY_MINUTES = (1, 5, 15)


class AccountBlockedError(ValueError):
    """Raised when a blocked account attempts a wallet operation
    (mapped to HTTP 403)."""


_SQLITE_WALLET_LOCKS: dict[str, Lock] = {}


def _wallet_lock_context(db: Session, account_id: str):
    # SQLite ignores SELECT FOR UPDATE. This process-local lock is only a
    # test/dev fallback; production PostgreSQL uses the database row lock below
    # and is safe across processes.
    if db.get_bind().dialect.name == "sqlite":
        return _SQLITE_WALLET_LOCKS.setdefault(account_id, Lock())
    return nullcontext()


def transition_payment(
    db: Session,
    payment: Payment,
    target: PaymentStatus,
    reason: str | None = None,
) -> None:
    previous = PaymentStatus(payment.status)
    PaymentStateMachine.transition(previous, target)
    payment.status = target.value
    payment.updated_at = datetime.now(timezone.utc)
    db.add(
        PaymentStatusHistory(
            payment_id=payment.id,
            from_status=previous.value,
            to_status=target.value,
            reason=reason,
        )
    )
    db.flush()


def queue_payment_notification(db: Session, payment: Payment, status: str) -> None:
    account = db.get(Account, payment.payer_account_id)
    enqueue_event(
        db,
        "payment.status.changed",
        {
            "payment_id": payment.id,
            "payment_reference": payment.payment_reference,
            "account_id": payment.payer_account_id,
            "phone_number": account.phone_number if account else "",
            "status": status,
            "total_amount": str(payment.total_amount),
            "biller_code": payment.biller_code,
        },
    )


def _finish_success(db: Session, payment: Payment) -> None:
    if payment.status == PaymentStatus.UNKNOWN.value:
        transition_payment(
            db, payment, PaymentStatus.COMPLETED, "Biller later confirmed payment"
        )
    elif payment.status == PaymentStatus.SENT_TO_BILLER.value:
        transition_payment(
            db, payment, PaymentStatus.COMPLETED, "Biller confirmed payment"
        )
    else:
        return
    wallet = db.scalar(
        select(Wallet)
        .where(Wallet.account_id == payment.payer_account_id)
        .with_for_update()
    )
    append_ledger(
        db,
        wallet,
        entry_type="CAPTURE",
        amount=payment.total_amount,
        available_delta=Decimal("0.00"),
        held_delta=-money(payment.total_amount),
        reference=payment.payment_reference,
        description="Capture payment hold",
        payment_id=payment.id,
    )
    payer = db.get(Account, payment.payer_account_id)
    commission = Decimal("0.00")
    if payer and payer.account_type == AccountType.AGENT.value:
        commission = money(payment.service_fee * Decimal("0.40"))
        if commission > 0:
            append_ledger(
                db,
                wallet,
                entry_type="AGENT_COMMISSION",
                amount=commission,
                available_delta=commission,
                held_delta=Decimal("0.00"),
                reference=payment.payment_reference,
                description="40% commission credited on completed payment",
                payment_id=payment.id,
            )
        db.add(
            Commission(
                payment_id=payment.id,
                agent_account_id=payer.id,
                amount=commission,
            )
        )
    payment.agent_commission = commission
    db.add(
        RevenueEntry(
            payment_id=payment.id,
            gross_fee=payment.service_fee,
            agent_commission=commission,
            net_revenue=money(payment.service_fee - commission),
        )
    )
    write_audit(
        db,
        action="PAYMENT_COMPLETED",
        entity_type="Payment",
        entity_id=payment.id,
        reason="Biller success",
    )
    queue_payment_notification(db, payment, "COMPLETED")


def _finish_failure(db: Session, payment: Payment, reason: str) -> None:
    if payment.status in (
        PaymentStatus.SENT_TO_BILLER.value,
        PaymentStatus.UNKNOWN.value,
    ):
        transition_payment(db, payment, PaymentStatus.FAILED, reason)
    if payment.status == PaymentStatus.FAILED.value:
        transition_payment(
            db,
            payment,
            PaymentStatus.REFUNDED,
            "Held funds released after confirmed biller failure",
        )
        wallet = db.scalar(
            select(Wallet)
            .where(Wallet.account_id == payment.payer_account_id)
            .with_for_update()
        )
        append_ledger(
            db,
            wallet,
            entry_type="HOLD_RELEASE",
            amount=payment.total_amount,
            available_delta=money(payment.total_amount),
            held_delta=-money(payment.total_amount),
            reference=payment.payment_reference,
            description="Release payment hold after confirmed failure",
            payment_id=payment.id,
        )
        write_audit(
            db,
            action="PAYMENT_HOLD_RELEASED",
            entity_type="Payment",
            entity_id=payment.id,
            reason=reason,
        )
        queue_payment_notification(db, payment, "FAILED")


def _finish_unknown(db: Session, payment: Payment, reason: str) -> None:
    if payment.status == PaymentStatus.SENT_TO_BILLER.value:
        transition_payment(db, payment, PaymentStatus.UNKNOWN, reason)
    payment.last_error = reason
    payment.retry_count = 0
    payment.next_retry_at = datetime.now(timezone.utc) + timedelta(
        minutes=RETRY_MINUTES[0]
    )
    queue_payment_notification(db, payment, "UNKNOWN")


def calculate_request_hash(
    payer_account_id: str, inquiry_id: str, beneficiary_account_id: str | None
) -> str:
    payload = {
        "payer_account_id": payer_account_id,
        "inquiry_id": inquiry_id,
        "beneficiary_account_id": beneficiary_account_id,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def create_payment(
    db: Session,
    *,
    payer_account_id: str,
    inquiry_id: str,
    idempotency_key: str,
    beneficiary_account_id: str | None = None,
    adapter=None,
    now: datetime | None = None,
) -> tuple[Payment, bool]:
    with _wallet_lock_context(db, payer_account_id):
        return _create_payment_locked(
            db,
            payer_account_id=payer_account_id,
            inquiry_id=inquiry_id,
            idempotency_key=idempotency_key,
            beneficiary_account_id=beneficiary_account_id,
            adapter=adapter,
            now=now,
        )


def _create_payment_locked(
    db: Session,
    *,
    payer_account_id: str,
    inquiry_id: str,
    idempotency_key: str,
    beneficiary_account_id: str | None = None,
    adapter=None,
    now: datetime | None = None,
) -> tuple[Payment, bool]:
    now = now or datetime.now(timezone.utc)
    if not idempotency_key or len(idempotency_key) > 128:
        raise ValueError("A valid idempotency key (1-128 characters) is required")
    # Lock the payer wallet before checking idempotency. This serializes concurrent
    # requests from the same wallet, including two simultaneous uses of one key.
    account = db.get(Account, payer_account_id)
    if not account:
        raise ValueError("Payer account was not found")
    wallet = db.scalar(
        select(Wallet)
        .where(Wallet.account_id == payer_account_id)
        .with_for_update()
    )
    if not wallet:
        raise ValueError("Wallet not found")

    request_hash = calculate_request_hash(
        payer_account_id, inquiry_id, beneficiary_account_id
    )
    existing = db.scalar(
        select(IdempotencyRecord).where(
            IdempotencyRecord.payer_account_id == payer_account_id,
            IdempotencyRecord.idempotency_key == idempotency_key,
        )
    )
    if existing:
        if existing.request_hash != request_hash:
            raise ValueError(
                "Idempotency key was already used with a different request payload "
                "(HTTP 409)"
            )
        return db.get(Payment, existing.payment_id), True

    inquiry = db.get(BillingInquiry, inquiry_id)
    if not account or not inquiry or inquiry.account_id != payer_account_id:
        raise ValueError("Payer account or billing inquiry was not found")
    inquiry_expiry = (
        inquiry.expires_at
        if inquiry.expires_at.tzinfo
        else inquiry.expires_at.replace(tzinfo=timezone.utc)
    )
    if inquiry_expiry < now:
        raise ValueError("Billing inquiry expired; run a new inquiry")
    service = db.get(BillerService, inquiry.service_id)
    if not service or not service.active:
        raise ValueError("Biller service is unavailable")
    blocked_until = account.blocked_until
    if blocked_until is not None and blocked_until.tzinfo is None:
        blocked_until = blocked_until.replace(tzinfo=timezone.utc)
    if account.status == AccountStatus.BLOCKED.value and (
        account.manual_block or blocked_until is None or blocked_until > now
    ):
        raise ValueError("Account is blocked")

    payment = Payment(
        payment_reference=f"PL-{uuid4().hex[:16].upper()}",
        inquiry_id=inquiry.id,
        payer_account_id=payer_account_id,
        beneficiary_account_id=beneficiary_account_id,
        service_id=inquiry.service_id,
        biller_code=inquiry.biller_code,
        customer_reference=inquiry.customer_reference,
        bill_amount=inquiry.bill_amount,
        service_fee=inquiry.service_fee,
        total_amount=inquiry.total_amount,
        status=PaymentStatus.INITIATED.value,
    )
    db.add(payment)
    db.flush()
    db.add(
        IdempotencyRecord(
            payer_account_id=payer_account_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            payment_id=payment.id,
        )
    )
    db.add(
        PaymentStatusHistory(
            payment_id=payment.id,
            from_status=None,
            to_status=PaymentStatus.INITIATED.value,
            reason="Payment created",
        )
    )

    fraud_reason = build_fraud_chain().check(
        db,
        FraudContext(
            account=account,
            bill_amount=money(inquiry.bill_amount),
            total_amount=money(inquiry.total_amount),
            now=now,
            current_payment_id=payment.id,
        ),
    )
    available, _ = wallet_balances(db, wallet)
    if fraud_reason or available < money(inquiry.total_amount):
        reason = fraud_reason or "Insufficient available wallet funds"
        transition_payment(db, payment, PaymentStatus.REJECTED, reason)
        payment.last_error = reason
        write_audit(
            db,
            action="PAYMENT_REJECTED",
            entity_type="Payment",
            entity_id=payment.id,
            reason=reason,
        )
        db.commit()
        return payment, False

    append_ledger(
        db,
        wallet,
        entry_type="HOLD",
        amount=inquiry.total_amount,
        available_delta=-money(inquiry.total_amount),
        held_delta=money(inquiry.total_amount),
        reference=payment.payment_reference,
        description="Reserve funds before biller dispatch",
        payment_id=payment.id,
    )
    transition_payment(
        db,
        payment,
        PaymentStatus.FUNDS_HELD,
        "Fraud checks passed and funds reserved",
    )
    transition_payment(
        db,
        payment,
        PaymentStatus.SENT_TO_BILLER,
        "Payment dispatched to biller adapter",
    )
    db.commit()

    adapter = adapter or BillerAdapterFactory.create(
        service_adapter_key(db, service.biller_id)
    )
    timed_out_reason = None
    transport_error_reason = None
    result = None
    try:
        result = adapter.pay(
            payment.payment_reference,
            payment.customer_reference,
            money(payment.bill_amount),
        )
    except (httpx.TimeoutException, TimeoutError) as exc:
        timed_out_reason = (
            f"Biller timeout after {settings_timeout()} seconds: "
            f"{exc.__class__.__name__}"
        )
    except (httpx.HTTPError, OSError) as exc:
        transport_error_reason = f"Biller transport error: {exc.__class__.__name__}"

    # The biller call happens outside the hold transaction. Re-lock and re-read the
    # payment before applying its outcome so a concurrent callback/retry cannot
    # capture or release the same hold twice.
    locked_payment = db.scalar(
        select(Payment)
        .where(Payment.id == payment.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if locked_payment and locked_payment.status in {
        PaymentStatus.SENT_TO_BILLER.value,
        PaymentStatus.UNKNOWN.value,
    }:
        if timed_out_reason:
            _finish_unknown(db, locked_payment, timed_out_reason)
        elif transport_error_reason:
            _finish_unknown(db, locked_payment, transport_error_reason)
        elif result and result.outcome == BillerResult.SUCCESS:
            locked_payment.external_reference = result.external_reference
            _finish_success(db, locked_payment)
        elif result and result.outcome == BillerResult.FAILED:
            locked_payment.external_reference = result.external_reference
            _finish_failure(
                db, locked_payment, result.message or "Biller refused payment"
            )
        elif result and result.outcome == BillerResult.ACCEPTED:
            locked_payment.external_reference = result.external_reference
            locked_payment.last_error = "Awaiting asynchronous TopUpNet callback"
        else:
            _finish_unknown(
                db,
                locked_payment,
                result.message if result else "Biller returned an unknown result",
            )
    db.commit()
    db.refresh(locked_payment)
    return locked_payment, False


def settings_timeout() -> float:
    from app.config import settings

    return settings.biller_timeout_seconds


def service_adapter_key(db: Session, biller_id: str) -> str:
    from app.models import Biller

    biller = db.get(Biller, biller_id)
    if not biller or not biller.active:
        raise ValueError("Biller is unavailable")
    return biller.adapter_key


def handle_topupnet_callback(db: Session, payload: dict) -> tuple[bool, Payment | None]:
    callback_id = str(payload.get("callback_id", ""))
    payment_reference = str(payload.get("payment_ref", ""))
    outcome = str(payload.get("status", "")).upper()
    if (
        not callback_id
        or not payment_reference
        or outcome not in {"SUCCESS", "FAILED"}
    ):
        raise ValueError("Callback payload is invalid")
    payment = db.scalar(
        select(Payment)
        .where(Payment.payment_reference == payment_reference)
        .with_for_update()
    )
    if not payment:
        raise ValueError("Payment reference not found")
    # Re-check the callback after locking the payment: concurrent deliveries of
    # the same callback serialize here, and only the first one can apply it.
    if db.get(ProcessedCallback, callback_id):
        write_audit(
            db,
            action="DUPLICATE_CALLBACK_IGNORED",
            entity_type="Payment",
            entity_id=payment.id,
            actor_role="BILLER",
            reason=f"Duplicate callback {callback_id}",
        )
        db.commit()
        return False, payment
    db.add(
        ProcessedCallback(
            callback_id=callback_id,
            payment_id=payment.id,
            outcome=outcome,
        )
    )
    if payment.status not in {
        PaymentStatus.SENT_TO_BILLER.value,
        PaymentStatus.UNKNOWN.value,
    }:
        db.commit()
        return False, payment
    if outcome == "SUCCESS":
        payment.external_reference = payload.get("provider_reference")
        _finish_success(db, payment)
    else:
        _finish_failure(
            db,
            payment,
            payload.get("reason") or "TopUpNet callback reported failure",
        )
    payment.next_retry_at = None
    db.commit()
    db.refresh(payment)
    return True, payment


def top_up_wallet(
    db: Session, account_id: str, amount: Decimal, method: str
) -> LedgerEntry:
    amount = money(amount)
    if amount <= 0:
        raise ValueError("Top-up amount must be positive")
    account = db.get(Account, account_id)
    if not account:
        raise ValueError("Account not found")
    blocked_until = account.blocked_until
    now = datetime.now(timezone.utc)
    if blocked_until is not None and blocked_until.tzinfo is None:
        blocked_until = blocked_until.replace(tzinfo=timezone.utc)
    if account.status == AccountStatus.BLOCKED.value and (
        account.manual_block or blocked_until is None or blocked_until > now
    ):
        raise AccountBlockedError("Blocked accounts cannot top up")
    wallet = db.scalar(
        select(Wallet)
        .where(Wallet.account_id == account_id)
        .with_for_update()
    )
    entry = append_ledger(
        db,
        wallet,
        entry_type=f"TOPUP_{method}",
        amount=amount,
        available_delta=amount,
        held_delta=Decimal("0.00"),
        reference=f"TOPUP-{uuid4().hex[:12].upper()}",
        description=f"Wallet top-up via {method}",
    )
    db.commit()
    return entry
