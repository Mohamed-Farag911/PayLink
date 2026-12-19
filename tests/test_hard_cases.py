from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from sqlalchemy import func, select
from fastapi.testclient import TestClient

from app.main import app
from app.models import (
    Account,
    AuditLog,
    Commission,
    LedgerEntry,
    Payment,
    ProcessedCallback,
    ReconciliationItem,
    SystemSetting,
    SettlementBatch,
    SettlementRecord,
    Wallet,
)
from app.services.ledger import wallet_balances
from app.services.reconciliation import process_settlement_batch
from app.workers.handlers import handle_payment_notification
from tests.conftest import create_inquiry, register_account, topup

ADMIN_HEADERS = {"X-Admin-Key": "local-admin-key-change-me"}


def make_payment(client, inquiry_id, account_id, key="idem-1"):
    return client.post(
        "/api/v1/payments",
        json={
            "payer_account_id": account_id,
            "inquiry_id": inquiry_id,
            "idempotency_key": key,
        },
    )


def test_hard_case_1_idempotent_retry_returns_original_payment(seeded, db_session):
    account_id = register_account(seeded)
    topup(seeded, account_id)
    inquiry = create_inquiry(seeded, account_id)
    first = make_payment(seeded, inquiry["id"], account_id, "duplicate-key-1")
    second = make_payment(seeded, inquiry["id"], account_id, "duplicate-key-1")
    assert first.status_code == 201 and second.status_code == 201
    assert first.json()["payment_id"] == second.json()["payment_id"]
    assert second.json()["duplicate_request"] is True
    with db_session() as db:
        payment_count = db.scalar(select(func.count(Payment.id)))
        hold_count = db.scalar(select(func.count(LedgerEntry.id)).where(LedgerEntry.entry_type == "HOLD"))
        assert payment_count == 1
        assert hold_count == 1


def test_hard_case_2_timeout_becomes_unknown_and_hold_remains(seeded):
    account_id = register_account(seeded)
    topup(seeded, account_id)
    inquiry = create_inquiry(seeded, account_id, reference="SLOW-METER-1")
    response = make_payment(seeded, inquiry["id"], account_id, "timeout-key")
    assert response.status_code == 201
    assert response.json()["status"] == "UNKNOWN"
    wallet = seeded.get(f"/api/v1/wallets/{account_id}").json()
    assert Decimal(wallet["available_balance"]) == Decimal("647.50")
    assert Decimal(wallet["held_balance"]) == Decimal("352.50")


def test_hard_case_3_aquaco_refusal_fails_then_releases_hold(seeded):
    account_id = register_account(seeded)
    topup(seeded, account_id)
    inquiry = create_inquiry(seeded, account_id, service_code="WATER", reference="FAIL-WATER-100")
    response = make_payment(seeded, inquiry["id"], account_id, "aquaco-failure")
    assert response.status_code == 201
    assert response.json()["status"] == "REFUNDED"
    wallet = seeded.get(f"/api/v1/wallets/{account_id}").json()
    assert Decimal(wallet["available_balance"]) == Decimal("1000.00")
    assert Decimal(wallet["held_balance"]) == Decimal("0.00")
    history = seeded.get(f"/api/v1/payments/{response.json()['payment_id']}").json()["history"]
    assert [row["to"] for row in history][-2:] == ["FAILED", "REFUNDED"]


def test_hard_case_4_concurrent_payments_do_not_overdraw(seeded, db_session):
    account_id = register_account(seeded)
    topup(seeded, account_id, "400.00")
    inquiry_one = create_inquiry(seeded, account_id, reference="METER-ONE")
    inquiry_two = create_inquiry(seeded, account_id, reference="METER-TWO")

    def execute(pair):
        inquiry_id, key = pair
        # Each worker gets its own TestClient, hence its own request/session lifecycle.
        with TestClient(app) as concurrent_client:
            response = concurrent_client.post(
                "/api/v1/payments",
                json={
                    "payer_account_id": account_id,
                    "inquiry_id": inquiry_id,
                    "idempotency_key": key,
                },
            )
            return response.status_code, response.json()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(execute, [(inquiry_one["id"], "concurrent-1"), (inquiry_two["id"], "concurrent-2")]))
    states = [body["status"] for _, body in results]
    assert states.count("COMPLETED") == 1
    assert states.count("REJECTED") == 1
    wallet = seeded.get(f"/api/v1/wallets/{account_id}").json()
    assert Decimal(wallet["available_balance"]) >= 0
    assert Decimal(wallet["held_balance"]) == 0


def test_hard_case_5_notification_outage_retries_then_marks_undelivered(db_session, seeded):
    from app.workers.handlers import NotificationProvider

    account_id = register_account(seeded)
    topup(seeded, account_id)
    inquiry = create_inquiry(seeded, account_id)
    payment_response = make_payment(seeded, inquiry["id"], account_id, "notify-fail")
    assert payment_response.json()["status"] == "COMPLETED"

    class DownProvider(NotificationProvider):
        def send(self, channel, recipient, message):
            return False

    with db_session() as db:
        payment = db.scalar(select(Payment).where(Payment.id == payment_response.json()["payment_id"]))
        records = handle_payment_notification(
            db,
            {
                "payment_id": payment.id,
                "payment_reference": payment.payment_reference,
                "account_id": account_id,
                "phone_number": "+201000000001",
                "status": "COMPLETED",
                "total_amount": str(payment.total_amount),
            },
            DownProvider(),
        )
        assert len(records) == 2
        assert all(row.status == "UNDELIVERED" and row.attempts == 4 for row in records)
        assert payment.status == "COMPLETED"


def test_hard_case_6_duplicate_topupnet_callback_is_ignored(seeded, db_session):
    account_id = register_account(seeded)
    topup(seeded, account_id)
    inquiry = create_inquiry(seeded, account_id, service_code="MOBILE_TOPUP", reference="01000000012", amount="50.00")
    response = make_payment(seeded, inquiry["id"], account_id, "topup-callback")
    assert response.json()["status"] == "SENT_TO_BILLER"
    payload = {
        "callback_id": "unique-topup-callback-0001",
        "payment_ref": response.json()["payment_reference"],
        "status": "SUCCESS",
        "provider_reference": "TOPUP-PROVIDER-1",
    }
    biller_auth = {"X-Callback-Secret": "local-topupnet-callback-secret"}
    first = seeded.post("/api/v1/billers/topupnet/callback", json=payload, headers=biller_auth)
    second = seeded.post("/api/v1/billers/topupnet/callback", json=payload, headers=biller_auth)
    assert first.json()["processed"] is True
    assert second.json()["processed"] is False
    with db_session() as db:
        payment = db.get(Payment, response.json()["payment_id"])
        callback_count = db.scalar(select(func.count(ProcessedCallback.callback_id)))
        capture_count = db.scalar(select(func.count(LedgerEntry.id)).where(LedgerEntry.entry_type == "CAPTURE", LedgerEntry.payment_id == payment.id))
        assert payment.status == "COMPLETED"
        assert callback_count == 1
        assert capture_count == 1
        duplicate_audit = db.scalar(select(func.count(AuditLog.id)).where(AuditLog.action == "DUPLICATE_CALLBACK_IGNORED"))
        assert duplicate_audit == 1


def test_hard_case_7_reconciliation_flags_status_mismatch_without_mutating_payment(seeded, db_session):
    account_id = register_account(seeded)
    topup(seeded, account_id)
    inquiry = create_inquiry(seeded, account_id)
    # Make a real successful payment, then simulate a disputed local status from the ledger/support side.
    response = make_payment(seeded, inquiry["id"], account_id, "recon-mismatch")
    payment_id = response.json()["payment_id"]
    with db_session() as db:
        payment = db.get(Payment, payment_id)
        payment.status = "FAILED"
        batch = SettlementBatch(biller_code="ELECTROCO", filename="electroco-settlement.csv", status="UPLOADED")
        db.add(batch)
        db.flush()
        db.add(SettlementRecord(batch_id=batch.id, payment_reference=payment.payment_reference, amount=payment.bill_amount, biller_status="COMPLETED"))
        db.commit()
        report = process_settlement_batch(db, batch.id)
        assert report.discrepancy_count == 1
        item = db.scalar(select(ReconciliationItem).where(ReconciliationItem.report_id == report.id))
        assert item.discrepancy_type == "STATUS_MISMATCH"
        assert item.review_status == "OPEN"
        assert payment.status == "FAILED"  # reconciliation flags; it does not silently rewrite a payment


def test_hard_case_8_new_biller_uses_integration_factory_without_payment_changes(seeded):
    from app.integrations.factory import BillerAdapterFactory

    class NewBillerAdapter:
        def __init__(self):
            pass

    BillerAdapterFactory.register("new_biller_adapter", NewBillerAdapter)
    response = seeded.post(
        "/api/v1/admin/billers",
        headers=ADMIN_HEADERS,
        json={
            "code": "NEWBILLER",
            "name": "New Utility",
            "protocol": "REST_JSON",
            "adapter_key": "new_biller_adapter",
            "active": True,
        },
    )
    assert response.status_code == 201, response.text
    assert "new_biller_adapter" in BillerAdapterFactory.registered_keys()


def test_completed_payment_refund_is_compensating_credit_and_does_not_change_payment_state(seeded):
    account_id = register_account(seeded)
    topup(seeded, account_id)
    inquiry = create_inquiry(seeded, account_id)
    payment_response = make_payment(seeded, inquiry["id"], account_id, "completed-refund")
    payment_id = payment_response.json()["payment_id"]
    refund = seeded.post(f"/api/v1/payments/{payment_id}/refund-requests", json={"requested_by": account_id, "reason": "Customer requested reversal"})
    assert refund.status_code == 201
    approved = seeded.post(f"/api/v1/support/refunds/{refund.json()['refund_request_id']}/approve", headers=ADMIN_HEADERS, json={"decided_by": account_id})
    assert approved.status_code == 200
    assert approved.json()["payment_status"] == "COMPLETED"
    assert approved.json()["payment_status_unchanged"] is True


def test_retry_worker_exhausts_three_unknown_retries_without_refund(seeded, db_session):
    from datetime import datetime, timedelta, timezone
    from app.services.retry import retry_due_unknown_payments

    account_id = register_account(seeded)
    topup(seeded, account_id)
    inquiry = create_inquiry(seeded, account_id, reference="SLOW-RETRY-METER")
    payment_response = make_payment(seeded, inquiry["id"], account_id, "retry-worker-key")
    payment_id = payment_response.json()["payment_id"]
    assert payment_response.json()["status"] == "UNKNOWN"
    base = datetime.now(timezone.utc)
    with db_session() as db:
        payment = db.get(Payment, payment_id)
        for retry_number in range(1, 4):
            payment.next_retry_at = base - timedelta(seconds=1)
            db.commit()
            processed = retry_due_unknown_payments(db, now=base + timedelta(minutes=retry_number * 20))
            assert processed == 1
            db.refresh(payment)
        assert payment.retry_count == 3
        assert payment.status == "UNKNOWN"
        assert payment.next_retry_at is None
        wallet = db.scalar(select(Wallet).where(Wallet.account_id == account_id))
        available, held = wallet_balances(db, wallet)
        assert available == Decimal("647.50")
        assert held == Decimal("352.50")


def test_openapi_exposes_at_least_twenty_rest_endpoints(seeded):
    schema = seeded.get("/openapi.json").json()
    operations = [method for path, methods in schema["paths"].items() for method in methods if method.lower() in {"get", "post", "put", "patch", "delete"}]
    assert len(operations) >= 20


def test_idempotency_key_with_different_payload_returns_conflict(seeded):
    account_id = register_account(seeded)
    topup(seeded, account_id)
    first_inquiry = create_inquiry(seeded, account_id, reference="METER-IDEM-ONE")
    second_inquiry = create_inquiry(seeded, account_id, reference="METER-IDEM-TWO")
    first = make_payment(seeded, first_inquiry["id"], account_id, "same-key-different-payload")
    second = make_payment(seeded, second_inquiry["id"], account_id, "same-key-different-payload")
    assert first.status_code == 201
    assert second.status_code == 409


def test_completed_payment_cannot_be_refunded_twice(seeded):
    account_id = register_account(seeded)
    topup(seeded, account_id)
    inquiry = create_inquiry(seeded, account_id)
    payment = make_payment(seeded, inquiry["id"], account_id, "refund-only-once")
    payment_id = payment.json()["payment_id"]
    request = seeded.post(f"/api/v1/payments/{payment_id}/refund-requests", json={"requested_by": account_id, "reason": "Refund once"})
    approved = seeded.post(f"/api/v1/support/refunds/{request.json()['refund_request_id']}/approve", headers=ADMIN_HEADERS, json={"decided_by": account_id})
    assert approved.status_code == 200
    second_request = seeded.post(f"/api/v1/payments/{payment_id}/refund-requests", json={"requested_by": account_id, "reason": "Try refund twice"})
    assert second_request.status_code == 400
    wallet = seeded.get(f"/api/v1/wallets/{account_id}").json()
    assert Decimal(wallet["available_balance"]) == Decimal("1000.00")


def test_admin_can_change_daily_limit_without_redeploying(seeded, db_session):
    with db_session() as db:
        db.add(Account(account_type="ADMIN", full_name="Test Admin", phone_number="+201000000098", verification_level="VERIFIED", status="ACTIVE"))
        db.commit()
    account_id = register_account(seeded)
    topup(seeded, account_id)
    inquiry = create_inquiry(seeded, account_id)

    updated = seeded.put(
        "/api/v1/admin/limits/basic_daily_limit_egp",
        headers=ADMIN_HEADERS,
        json={"value": "300.00"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["value"] == "300.00"
    with db_session() as db:
        stored_setting = db.get(SystemSetting, "basic_daily_limit_egp")
        audit = db.scalar(select(AuditLog).where(AuditLog.action == "RUNTIME_SETTING_UPDATED"))
        assert stored_setting.value == "300.00"
        assert stored_setting.updated_by is not None
        assert audit is not None and audit.actor_id == stored_setting.updated_by
        assert audit.reason == "basic_daily_limit_egp=300.00"

    rejected = make_payment(seeded, inquiry["id"], account_id, "new-runtime-limit")
    assert rejected.status_code == 201
    assert rejected.json()["status"] == "REJECTED"
    assert "Daily payment limit exceeded" in rejected.json()["message"]


def test_admin_can_disable_service_without_redeploying(seeded):
    services = seeded.get("/api/v1/billers").json()
    service = next(item for biller in services for item in biller["services"] if item["code"] == "ELECTRICITY")
    response = seeded.patch(
        f"/api/v1/admin/services/{service['id']}",
        headers=ADMIN_HEADERS,
        json={"active": False},
    )
    assert response.status_code == 200, response.text
    assert response.json()["active"] is False

    account_id = register_account(seeded)
    inquiry = seeded.post(
        "/api/v1/inquiries",
        json={
            "account_id": account_id,
            "service_code": "ELECTRICITY",
            "customer_reference": "METER-DISABLED",
        },
    )
    assert inquiry.status_code == 400


def test_agent_wallet_pays_and_receives_forty_percent_commission(seeded, db_session):
    agent_id = register_account(seeded, phone="+201000000099", account_type="AGENT")
    topup(seeded, agent_id)
    inquiry = create_inquiry(seeded, agent_id, reference="WALK-IN-CUSTOMER-REF")

    response = seeded.post(
        "/api/v1/payments",
        json={
            "payer_account_id": agent_id,
            "beneficiary_account_id": None,
            "inquiry_id": inquiry["id"],
            "idempotency_key": "agent-commission-1",
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "COMPLETED"

    wallet = seeded.get(f"/api/v1/wallets/{agent_id}").json()
    assert Decimal(wallet["available_balance"]) == Decimal("648.50")
    assert Decimal(wallet["held_balance"]) == Decimal("0.00")

    with db_session() as db:
        commission = db.scalar(select(Commission).where(Commission.agent_account_id == agent_id))
        payment = db.scalar(select(Payment).where(Payment.id == response.json()["payment_id"]))
        assert commission is not None
        assert commission.amount == Decimal("1.00")
        assert payment.agent_commission == Decimal("1.00")


def test_admin_runtime_limit_validation_and_settings_listing(seeded):
    listed = seeded.get("/api/v1/admin/limits", headers=ADMIN_HEADERS)
    assert listed.status_code == 200
    assert len(listed.json()) == 8

    non_finite = seeded.put(
        "/api/v1/admin/limits/basic_daily_limit_egp",
        headers=ADMIN_HEADERS,
        json={"value": "NaN"},
    )
    assert non_finite.status_code == 400

    invalid_bounds = seeded.put(
        "/api/v1/admin/limits/maximum_single_payment_egp",
        headers=ADMIN_HEADERS,
        json={"value": "4.00"},
    )
    assert invalid_bounds.status_code == 400

    unknown_setting = seeded.put(
        "/api/v1/admin/limits/does_not_exist",
        headers=ADMIN_HEADERS,
        json={"value": "100"},
    )
    assert unknown_setting.status_code == 400
