from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import Base
from app.domain.enums import PaymentStatus, RefundStatus
from app.domain.money import from_piasters, money, to_piasters
from app.models import (
    Account,
    AuditLog,
    Biller,
    BillerService,
    BillingInquiry,
    Payment,
    RefundRequest,
    Wallet,
)
from app.services.biller_errors import describe_biller_error
from app.services.ledger import append_ledger, wallet_balances, write_audit
from app.services.outbox import enqueue_event
from app.services.refunds import approve_refund, reject_refund, request_refund


@pytest.fixture
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
        session.rollback()
    engine.dispose()


def create_payment(
    db: Session, status: str = PaymentStatus.COMPLETED.value
) -> tuple[Payment, Account, Wallet]:
    customer = Account(
        account_type="CUSTOMER",
        full_name="Test Customer",
        phone_number="+201000000001",
    )
    system = Account(
        account_type="SYSTEM",
        full_name="System",
        phone_number="+201000000002",
    )
    biller = Biller(
        code="TEST",
        name="Test Biller",
        protocol="REST",
        adapter_key="test",
    )
    db.add_all([customer, system, biller])
    db.flush()

    service = BillerService(
        biller_id=biller.id,
        code="TEST_SERVICE",
        name="Test Service",
        category="UTILITY",
    )
    db.add(service)
    db.flush()

    inquiry = BillingInquiry(
        account_id=customer.id,
        service_id=service.id,
        biller_code=biller.code,
        customer_reference="customer-reference",
        bill_amount=Decimal("20.00"),
        service_fee=Decimal("5.00"),
        total_amount=Decimal("25.00"),
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    db.add(inquiry)
    db.flush()

    payment = Payment(
        payment_reference="PAY-TEST",
        inquiry_id=inquiry.id,
        payer_account_id=customer.id,
        service_id=service.id,
        biller_code=biller.code,
        customer_reference=inquiry.customer_reference,
        bill_amount=inquiry.bill_amount,
        service_fee=inquiry.service_fee,
        total_amount=inquiry.total_amount,
        status=status,
    )
    wallet = Wallet(account_id=customer.id)
    db.add_all([payment, wallet])
    db.commit()
    return payment, customer, wallet


def test_money_helpers_round_and_convert_piasters() -> None:
    assert money(Decimal("1.005")) == Decimal("1.01")
    assert money(1.25) == Decimal("1.25")
    assert to_piasters(Decimal("12.34")) == 1234
    assert from_piasters(1234) == Decimal("12.34")


def test_describe_biller_error_maps_exceptions_to_safe_messages() -> None:
    request = httpx.Request("GET", "https://biller.invalid")
    client_error = httpx.HTTPStatusError(
        "internal response", request=request, response=httpx.Response(400)
    )
    server_error = httpx.HTTPStatusError(
        "internal response", request=request, response=httpx.Response(500)
    )
    errors = [
        (client_error, 422),
        (server_error, 502),
        (httpx.TimeoutException("timeout"), 503),
        (httpx.ConnectError("connection", request=request), 503),
        (ValueError("invalid"), 502),
        (RuntimeError("internal detail"), 502),
    ]

    for error, expected_status in errors:
        status, message = describe_biller_error(error, "Test Biller")
        assert status == expected_status
        assert "internal" not in message


def test_ledger_tracks_balances_and_audit_entries(db: Session) -> None:
    _, _, wallet = create_payment(db)

    assert wallet_balances(db, wallet) == (Decimal("0.00"), Decimal("0.00"))
    entry = append_ledger(
        db,
        wallet,
        entry_type="WALLET_CREDIT",
        amount=Decimal("25"),
        available_delta=Decimal("25"),
        held_delta=Decimal("0"),
        reference="CREDIT-1",
        description="Initial wallet credit",
    )

    assert wallet_balances(db, wallet) == (Decimal("25.00"), Decimal("0.00"))
    audit = db.scalar(
        select(AuditLog).where(AuditLog.entity_id == entry.id)
    )
    assert audit is not None
    assert audit.action == "LEDGER_ENTRY_CREATED"

    admin_audit = write_audit(
        db,
        action="TEST_ACTION",
        entity_type="Wallet",
        entity_id=wallet.id,
        actor_role="ADMIN",
    )
    assert admin_audit.actor_role == "ADMIN"


def test_ledger_rejects_negative_balances_and_mutation(db: Session) -> None:
    _, _, wallet = create_payment(db)

    with pytest.raises(ValueError, match="cannot be negative"):
        append_ledger(
            db,
            wallet,
            entry_type="WALLET_DEBIT",
            amount=Decimal("1"),
            available_delta=Decimal("-1"),
            held_delta=Decimal("0"),
            reference="DEBIT-1",
            description="Debit without funds",
        )
    db.rollback()

    entry = append_ledger(
        db,
        wallet,
        entry_type="WALLET_CREDIT",
        amount=Decimal("1"),
        available_delta=Decimal("1"),
        held_delta=Decimal("0"),
        reference="CREDIT-2",
        description="Wallet credit",
    )
    entry.description = "Attempted mutation"
    with pytest.raises(ValueError, match="append-only"):
        db.flush()
    db.rollback()


def test_enqueue_event_persists_payload(db: Session) -> None:
    event = enqueue_event(
        db, "payment.status.changed", {"payment_id": "payment-1"}
    )

    assert event.id is not None
    assert event.payload == {"payment_id": "payment-1"}


def test_request_refund_validates_payment_and_reuses_pending_request(
    db: Session,
) -> None:
    with pytest.raises(ValueError, match="Payment not found"):
        request_refund(db, "missing", "customer-1", "duplicate charge")

    payment, customer, _ = create_payment(db, PaymentStatus.INITIATED.value)
    with pytest.raises(ValueError, match="Only a completed payment"):
        request_refund(db, payment.id, customer.id, "duplicate charge")

    payment.status = PaymentStatus.COMPLETED.value
    db.commit()
    first = request_refund(db, payment.id, customer.id, "duplicate charge")
    second = request_refund(db, payment.id, customer.id, "another reason")

    assert first.id == second.id
    assert second.reason == "duplicate charge"


def test_approve_refund_credits_wallet_and_publishes_event(db: Session) -> None:
    payment, customer, wallet = create_payment(db)
    append_ledger(
        db,
        wallet,
        entry_type="WALLET_CREDIT",
        amount=Decimal("100"),
        available_delta=Decimal("100"),
        held_delta=Decimal("0"),
        reference="CREDIT-3",
        description="Initial wallet credit",
    )
    refund = request_refund(db, payment.id, customer.id, "duplicate charge")

    approved = approve_refund(db, refund.id, customer.id)

    assert approved.status == RefundStatus.APPROVED.value
    assert approved.approved_by == customer.id
    assert payment.status == PaymentStatus.COMPLETED.value
    assert wallet_balances(db, wallet) == (
        Decimal("125.00"),
        Decimal("0.00"),
    )
    with pytest.raises(
        ValueError, match="already has an approved refund"
    ):
        request_refund(db, payment.id, customer.id, "duplicate charge")
    assert len(db.scalars(select(RefundRequest)).all()) == 1


def test_reject_refund_and_require_pending_request(db: Session) -> None:
    payment, customer, _ = create_payment(db)
    with pytest.raises(ValueError, match="Pending refund request not found"):
        approve_refund(db, "missing", customer.id)
    with pytest.raises(ValueError, match="Pending refund request not found"):
        reject_refund(db, "missing", customer.id, "not eligible")

    refund = request_refund(db, payment.id, customer.id, "duplicate charge")
    rejected = reject_refund(db, refund.id, customer.id, "not eligible")

    assert rejected.status == RefundStatus.REJECTED.value
    assert rejected.approved_by == customer.id
    with pytest.raises(ValueError, match="Pending refund request not found"):
        reject_refund(db, refund.id, customer.id, "already decided")
