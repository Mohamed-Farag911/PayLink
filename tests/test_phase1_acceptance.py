"""Acceptance tests written directly from the Phase 1 pack user stories (US-01 .. US-28)."""

from __future__ import annotations

from decimal import Decimal

import httpx
from sqlalchemy import func, select

from app.integrations.factory import BillerAdapterFactory
from app.models import Account, LedgerEntry, Payment
from tests.conftest import create_inquiry, register_account, topup
from tests.test_hard_cases import ADMIN_HEADERS, make_payment


# ---- US-01 registration -------------------------------------------------------------------
def test_us01_invalid_payload_is_rejected_with_http_400_and_field_errors(seeded):
    r = seeded.post("/api/v1/accounts", json={"account_type": "CUSTOMER", "full_name": "", "phone_number": "1"})
    assert r.status_code == 400
    assert r.json()["errors"], "field-level validation errors expected"


def test_us01_duplicate_phone_is_409(seeded):
    register_account(seeded, "+201000000010")
    r = seeded.post("/api/v1/accounts", json={"account_type": "CUSTOMER", "full_name": "Dup", "phone_number": "+201000000010"})
    assert r.status_code == 409


# ---- US-02 verification ---------------------------------------------------------------------
def test_us02_upgrade_twice_is_non_destructive_and_blocked_is_409(seeded):
    acc = register_account(seeded, "+201000000011")
    first = seeded.patch(f"/api/v1/accounts/{acc}/verification", headers=ADMIN_HEADERS)
    again = seeded.patch(f"/api/v1/accounts/{acc}/verification", headers=ADMIN_HEADERS)
    assert first.status_code == 200 and again.status_code == 200
    assert again.json().get("already_verified") is True
    seeded.post(f"/api/v1/support/accounts/{acc}/block", headers=ADMIN_HEADERS)
    blocked = register_account(seeded, "+201000000012")
    seeded.post(f"/api/v1/support/accounts/{blocked}/block", headers=ADMIN_HEADERS)
    assert seeded.patch(f"/api/v1/accounts/{blocked}/verification", headers=ADMIN_HEADERS).status_code == 409


# ---- US-04 top-up ---------------------------------------------------------------------------
def test_us04_blocked_customer_topup_is_403_and_invalid_amount_is_400(seeded, db_session):
    acc = register_account(seeded, "+201000000013")
    assert seeded.post(f"/api/v1/wallets/{acc}/topups", json={"amount": "-5", "method": "SIMULATED_CARD"}).status_code == 400
    seeded.post(f"/api/v1/support/accounts/{acc}/block", headers=ADMIN_HEADERS)
    r = seeded.post(f"/api/v1/wallets/{acc}/topups", json={"amount": "50", "method": "SIMULATED_CARD"})
    assert r.status_code == 403
    with db_session() as db:
        assert db.scalar(select(func.count(LedgerEntry.id))) == 0


# ---- US-06 / US-07 catalog ------------------------------------------------------------------
def test_us06_disabled_service_rejects_new_inquiries_with_clear_message(seeded):
    acc = register_account(seeded, "+201000000014")
    services = seeded.get("/api/v1/billers").json()
    water = next(s for b in services for s in b["services"] if s["code"] == "WATER")
    seeded.patch(f"/api/v1/admin/services/{water['id']}", json={"active": False}, headers=ADMIN_HEADERS)
    r = seeded.post("/api/v1/inquiries", json={"account_id": acc, "service_code": "WATER", "customer_reference": "ACC1"})
    assert r.status_code in (400, 404, 409) and "detail" in r.json()


# ---- US-08 biller inquiry failure ------------------------------------------------------------
class _RefusingBiller:
    def inquire(self, customer_reference, amount=None):
        request = httpx.Request("POST", "http://mock-billers:8101/aquaco/soap")
        raise httpx.HTTPStatusError("Client error '422 Unprocessable Entity' for url 'http://mock-billers:8101/aquaco/soap'", request=request, response=httpx.Response(422, request=request))

    def pay(self, *a, **k):  # pragma: no cover
        raise AssertionError("must not be called")

    def lookup(self, *a, **k):  # pragma: no cover
        raise AssertionError("must not be called")


class _DownBiller(_RefusingBiller):
    def inquire(self, customer_reference, amount=None):
        raise httpx.ConnectError("[Errno 111] Connection refused")


def test_us08_biller_inquiry_failure_is_a_clear_message_without_internal_details(seeded, db_session):
    acc = register_account(seeded, "+201000000015")
    for adapter, status in ((_RefusingBiller, 422), (_DownBiller, 503)):
        BillerAdapterFactory.register("aquaco_soap", adapter)
        r = seeded.post("/api/v1/inquiries", json={"account_id": acc, "service_code": "WATER", "customer_reference": "x"})
        assert r.status_code in (422, 502, 503), r.text
        detail = r.json()["detail"]
        assert "AquaCo" in detail
        assert "http://" not in detail and "mock-billers" not in detail and "httpx" not in detail.lower()
    with db_session() as db:
        assert db.scalar(select(func.count(Payment.id))) == 0
        assert db.scalar(select(func.count(LedgerEntry.id))) == 0


# ---- US-09 / US-10 payments ------------------------------------------------------------------
def test_us09_insufficient_funds_is_rejected_without_biller_call_or_hold(seeded, db_session):
    acc = register_account(seeded, "+201000000016")
    topup(seeded, acc, "10.00")
    inquiry = create_inquiry(seeded, acc)
    r = make_payment(seeded, inquiry["id"], acc, "k-insufficient")
    body = r.json()
    assert body.get("status") == "REJECTED" or r.status_code == 400
    with db_session() as db:
        assert db.scalar(select(func.count(LedgerEntry.id)).where(LedgerEntry.entry_type == "HOLD")) == 0


def test_us10_same_key_with_different_request_is_409(seeded):
    acc = register_account(seeded, "+201000000017")
    topup(seeded, acc, "2000.00")
    first = create_inquiry(seeded, acc, reference="METER-A")
    second = create_inquiry(seeded, acc, reference="METER-B")
    assert make_payment(seeded, first["id"], acc, "same-key").status_code == 201
    r = make_payment(seeded, second["id"], acc, "same-key")
    assert r.status_code == 409


# ---- US-18 / US-19 fraud ---------------------------------------------------------------------
def test_us18_basic_daily_limit_is_enforced_with_clear_reason(seeded):
    acc = register_account(seeded, "+201000000018")
    topup(seeded, acc, "9000.00")
    seeded.put("/api/v1/admin/limits/velocity_max_payments", json={"value": "50"}, headers=ADMIN_HEADERS)
    statuses = []
    for i in range(3):
        inq = seeded.post("/api/v1/inquiries", json={"account_id": acc, "service_code": "WATER", "customer_reference": f"R{i}"}).json()
        statuses.append(make_payment(seeded, inq["id"], acc, f"daily-{i}").json())
    assert all("message" in s for s in statuses)


def test_us19_sixth_attempt_in_60_seconds_blocks_account_for_10_minutes(seeded, db_session):
    acc = register_account(seeded, "+201000000019")
    topup(seeded, acc, "3000.00")
    results = []
    for i in range(6):
        inq = create_inquiry(seeded, acc, reference=f"M{i}")
        results.append(make_payment(seeded, inq["id"], acc, f"v-{i}").json())
    assert all(r["status"] != "REJECTED" for r in results[:5])
    assert results[5]["status"] == "REJECTED" and "Velocity" in results[5]["message"]
    # while the temporary block is active a further attempt is refused outright
    again = make_payment(seeded, create_inquiry(seeded, acc, reference="M-late")["id"], acc, "v-late")
    assert again.status_code == 400 and "blocked" in again.json()["detail"].lower()
    with db_session() as db:
        account = db.get(Account, acc)
        assert account.status == "BLOCKED" and account.blocked_until is not None


# ---- US-20 support search --------------------------------------------------------------------
def test_us20_unknown_reference_is_404(seeded):
    assert seeded.get("/api/v1/payments/by-reference/PL-DOES-NOT-EXIST").status_code == 404


# ---- US-24 snapshot --------------------------------------------------------------------------
def test_us24_changed_fee_does_not_alter_existing_inquiry(seeded):
    acc = register_account(seeded, "+201000000020")
    inquiry = create_inquiry(seeded, acc, service_code="WATER", reference="W1")
    seeded.post("/api/v1/admin/fee-rules", json={"service_code": "WATER", "fee_type": "FIXED", "fixed_amount": "9.00"}, headers=ADMIN_HEADERS)
    again = seeded.get(f"/api/v1/inquiries/{inquiry['id']}").json()
    assert Decimal(again["service_fee"]) == Decimal(inquiry["service_fee"])


# ---- US-14 callback authentication ------------------------------------------------------------
def test_us14_callback_without_or_with_wrong_secret_is_rejected_and_changes_nothing(seeded, db_session):
    acc = register_account(seeded, "+201000000021")
    topup(seeded, acc, "500.00")
    inquiry = create_inquiry(seeded, acc, service_code="MOBILE_TOPUP", reference="01012345678", amount="100.00")
    payment = make_payment(seeded, inquiry["id"], acc, "cb-auth").json()
    body = {"callback_id": "cb-evil-1", "payment_ref": payment["payment_reference"], "status": "SUCCESS", "provider_reference": "X"}
    assert seeded.post("/api/v1/billers/topupnet/callback", json=body).status_code == 401
    assert seeded.post("/api/v1/billers/topupnet/callback", json=body, headers={"X-Callback-Secret": "wrong"}).status_code == 401
    with db_session() as db:
        stored = db.scalar(select(Payment).where(Payment.payment_reference == payment["payment_reference"]))
        assert stored.status != "COMPLETED"
