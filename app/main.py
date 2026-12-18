from __future__ import annotations

import csv
import hmac
import io
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.security import require_admin
from app.config import settings
from app.database import get_db
from app.domain.enums import AccountStatus, PaymentStatus
from app.domain.money import money
from app.models import (
    Account,
    AuditLog,
    Biller,
    BillerService,
    BillingInquiry,
    Commission,
    FeeRule,
    LedgerEntry,
    NotificationRecord,
    Payment,
    PaymentStatusHistory,
    Promotion,
    RefundRequest,
    ReconciliationItem,
    ReconciliationReport,
    SettlementBatch,
    SettlementRecord,
    Wallet,
)
from app.schemas import (
    AccountCreate,
    AccountOut,
    BillerCreate,
    FeeRuleCreate,
    InquiryRequest,
    PaymentCreate,
    PromotionCreate,
    RefundCreate,
    RefundDecision,
    ServiceCreate,
    ServiceUpdate,
    SettingUpdate,
    TopUpNetCallback,
    TopUpRequest,
)
from app.services.biller_errors import describe_biller_error
from app.services.catalog import run_inquiry, service_view
from app.services.ledger import wallet_balances, write_audit
from app.services.outbox import enqueue_event
from app.services.payments import AccountBlockedError, create_payment, handle_topupnet_callback, top_up_wallet
from app.services.refunds import approve_refund, reject_refund, request_refund
from app.services.runtime_config import get_runtime_setting, list_runtime_settings, update_runtime_setting

app = FastAPI(
    title="PayLink API",
    version="2.0.0",
    description=("PayLink bill-payment and wallet backend. Modular monolith API with PostgreSQL, biller adapters, and event-driven notification/reconciliation workers."),
    openapi_tags=[
        {"name": "Accounts & Wallet", "description": "Customer/agent accounts, wallets, ledger and top-ups."},
        {"name": "Biller Catalog", "description": "Billers, services and required inquiry fields."},
        {"name": "Payments", "description": "Payment orchestration, idempotency, callbacks and refunds."},
        {"name": "Admin & Support", "description": "Protected operational configuration and support actions."},
        {"name": "Notifications & Reconciliation", "description": "Event-driven messages and settlement reporting."},
    ],
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],  # includes X-Admin-Key
)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request, exc: RequestValidationError):
    errors = [{"field": ".".join(str(p) for p in e["loc"] if p not in ("body", "query")), "message": e["msg"]} for e in exc.errors()]
    summary = "; ".join(f"{e['field']}: {e['message']}" if e["field"] else e["message"] for e in errors)
    return JSONResponse(status_code=400, content={"detail": f"Validation failed - {summary}", "errors": errors})


def fail(exc: Exception, code: int = 400):
    message = str(exc)
    if "HTTP 409" in message or "different request payload" in message:
        code = 409
    raise HTTPException(status_code=code, detail=message) from exc


@app.get("/", tags=["Health"])
def root():
    return {"application": "PayLink", "version": "2.0.0", "docs": "/docs"}


@app.get("/health", tags=["Health"])
def health():
    return {"status": "healthy", "application": "PayLink"}


@app.get("/ready", tags=["Health"])
def readiness(db: Session = Depends(get_db)):
    try:
        db.execute(select(1))
        return {"status": "ready", "database": "reachable"}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database is not ready") from exc


# ---------------------------- Accounts & Wallet ----------------------------


@app.post("/api/v1/accounts", response_model=AccountOut, status_code=201, tags=["Accounts & Wallet"])
def register_account(payload: AccountCreate, db: Session = Depends(get_db)):
    duplicate = db.scalar(select(Account).where(Account.phone_number == payload.phone_number))
    if duplicate:
        raise HTTPException(status_code=409, detail="Phone number is already registered")
    if payload.email and db.scalar(select(Account).where(Account.email == payload.email)):
        raise HTTPException(status_code=409, detail="Email is already registered")
    account = Account(
        account_type=payload.account_type,
        full_name=payload.full_name,
        phone_number=payload.phone_number,
        email=payload.email,
        verification_level="BASIC" if payload.account_type == "CUSTOMER" else "VERIFIED",
        status="ACTIVE",
    )
    db.add(account)
    db.flush()
    wallet = Wallet(account_id=account.id, currency=settings.currency)
    db.add(wallet)
    write_audit(db, action="ACCOUNT_REGISTERED", entity_type="Account", entity_id=account.id, actor_id=account.id, actor_role=account.account_type)
    db.commit()
    db.refresh(account)
    return account


@app.get("/api/v1/accounts/lookup/by-phone", response_model=AccountOut, tags=["Accounts & Wallet"])
def lookup_account_by_phone(phone_number: str, db: Session = Depends(get_db)):
    """Front-end sign-in helper (demo only: PayLink Phase 2 has no password/token auth)."""
    account = db.scalar(select(Account).where(Account.phone_number == phone_number.strip()))
    if not account or account.account_type == "SYSTEM":
        raise HTTPException(status_code=404, detail="No account is registered with this phone number")
    return account


@app.get("/api/v1/accounts/{account_id}", response_model=AccountOut, tags=["Accounts & Wallet"])
def get_account(account_id: str, db: Session = Depends(get_db)):
    account = db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    return account


@app.patch("/api/v1/accounts/{account_id}/verification", tags=["Accounts & Wallet"], dependencies=[Depends(require_admin)])
def upgrade_verification(account_id: str, db: Session = Depends(get_db), reason: str = "KYC verified"):
    account = db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    if account.status == AccountStatus.BLOCKED.value and (account.manual_block or (account.blocked_until and account.blocked_until > datetime.now(timezone.utc))):
        raise HTTPException(status_code=409, detail="Blocked accounts cannot change verification tier")
    if account.verification_level == "VERIFIED":
        return {"account_id": account.id, "verification_level": account.verification_level, "daily_limit_egp": get_runtime_setting(db, "verified_daily_limit_egp"), "already_verified": True}
    account.verification_level = "VERIFIED"
    write_audit(db, action="ACCOUNT_VERIFIED", entity_type="Account", entity_id=account.id, actor_role="ADMIN", reason=reason)
    db.commit()
    return {"account_id": account.id, "verification_level": account.verification_level, "daily_limit_egp": get_runtime_setting(db, "verified_daily_limit_egp"), "already_verified": False}


@app.post("/api/v1/support/accounts/{account_id}/block", tags=["Admin & Support"], dependencies=[Depends(require_admin)])
def block_account(account_id: str, db: Session = Depends(get_db), reason: str = "Support block"):
    account = db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    account.status = "BLOCKED"
    account.manual_block = True
    account.blocked_until = None
    write_audit(db, action="ACCOUNT_BLOCKED", entity_type="Account", entity_id=account.id, actor_role="SUPPORT", reason=reason)
    db.commit()
    return {"account_id": account.id, "status": account.status}


@app.post("/api/v1/support/accounts/{account_id}/unblock", tags=["Admin & Support"], dependencies=[Depends(require_admin)])
def unblock_account(account_id: str, db: Session = Depends(get_db), reason: str = "Support unblock"):
    account = db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    account.status = "ACTIVE"
    account.manual_block = False
    account.blocked_until = None
    write_audit(db, action="ACCOUNT_UNBLOCKED", entity_type="Account", entity_id=account.id, actor_role="SUPPORT", reason=reason)
    db.commit()
    return {"account_id": account.id, "status": account.status}


@app.get("/api/v1/wallets/{account_id}", tags=["Accounts & Wallet"])
def get_wallet_balance(account_id: str, db: Session = Depends(get_db)):
    wallet = db.scalar(select(Wallet).where(Wallet.account_id == account_id))
    if not wallet:
        raise HTTPException(status_code=404, detail="Wallet not found")
    available, held = wallet_balances(db, wallet)
    return {"wallet_id": wallet.id, "account_id": account_id, "currency": wallet.currency, "available_balance": str(available), "held_balance": str(held)}


@app.post("/api/v1/wallets/{account_id}/topups", status_code=201, tags=["Accounts & Wallet"])
def top_up(account_id: str, payload: TopUpRequest, db: Session = Depends(get_db)):
    try:
        entry = top_up_wallet(db, account_id, payload.amount, payload.method)
    except AccountBlockedError as exc:
        fail(exc, 403)
    except ValueError as exc:
        fail(exc)
    return {"ledger_entry_id": entry.id, "reference": entry.reference, "amount": str(entry.amount), "entry_type": entry.entry_type}


@app.get("/api/v1/wallets/{account_id}/ledger", tags=["Accounts & Wallet"])
def get_ledger(account_id: str, limit: int = 100, db: Session = Depends(get_db)):
    wallet = db.scalar(select(Wallet).where(Wallet.account_id == account_id))
    if not wallet:
        raise HTTPException(status_code=404, detail="Wallet not found")
    rows = db.scalars(select(LedgerEntry).where(LedgerEntry.wallet_id == wallet.id).order_by(LedgerEntry.created_at.desc()).limit(min(limit, 500))).all()
    return [
        {
            "id": x.id,
            "type": x.entry_type,
            "amount": str(x.amount),
            "available_delta": str(x.available_delta),
            "held_delta": str(x.held_delta),
            "reference": x.reference,
            "description": x.description,
            "created_at": x.created_at,
        }
        for x in rows
    ]


@app.get("/api/v1/accounts/{account_id}/transactions", tags=["Accounts & Wallet"])
def transaction_history(account_id: str, page: int = 1, page_size: int = 20, db: Session = Depends(get_db)):
    size = min(max(page_size, 1), 100)
    payments = db.scalars(select(Payment).where(Payment.payer_account_id == account_id).order_by(Payment.created_at.desc()).offset((page - 1) * size).limit(size)).all()
    total = db.scalar(select(func.count(Payment.id)).where(Payment.payer_account_id == account_id)) or 0
    return {
        "page": page,
        "page_size": size,
        "total": total,
        "items": [
            {
                "payment_reference": p.payment_reference,
                "biller_code": p.biller_code,
                "amount": str(p.bill_amount),
                "fee": str(p.service_fee),
                "total": str(p.total_amount),
                "status": p.status,
                "created_at": p.created_at,
            }
            for p in payments
        ],
    }


# -------------------------------- Biller Catalog ---------------------------


@app.get("/api/v1/billers", tags=["Biller Catalog"])
def list_billers(db: Session = Depends(get_db)):
    billers = db.scalars(select(Biller).where(Biller.active.is_(True)).order_by(Biller.name)).all()
    output = []
    for biller in billers:
        services = db.scalars(select(BillerService).where(BillerService.biller_id == biller.id, BillerService.active.is_(True))).all()
        output.append({"code": biller.code, "name": biller.name, "protocol": biller.protocol, "services": [service_view(db, s) for s in services]})
    return output


@app.get("/api/v1/billers/{biller_code}", tags=["Biller Catalog"])
def get_biller(biller_code: str, db: Session = Depends(get_db)):
    biller = db.scalar(select(Biller).where(Biller.code == biller_code.upper(), Biller.active.is_(True)))
    if not biller:
        raise HTTPException(status_code=404, detail="Active biller not found")
    services = db.scalars(select(BillerService).where(BillerService.biller_id == biller.id)).all()
    return {"code": biller.code, "name": biller.name, "protocol": biller.protocol, "active": biller.active, "services": [service_view(db, s) for s in services]}


@app.get("/api/v1/admin/billers", tags=["Admin & Support"], dependencies=[Depends(require_admin)])
def admin_list_billers(db: Session = Depends(get_db)):
    """All billers (including inactive) with ids and every service, for the admin console."""
    from app.integrations.factory import BillerAdapterFactory

    out = []
    for biller in db.scalars(select(Biller).order_by(Biller.name)).all():
        services = db.scalars(select(BillerService).where(BillerService.biller_id == biller.id)).all()
        out.append(
            {
                "id": biller.id,
                "code": biller.code,
                "name": biller.name,
                "protocol": biller.protocol,
                "adapter_key": biller.adapter_key,
                "active": biller.active,
                "services": [service_view(db, s) for s in services],
            }
        )
    return {"billers": out, "adapter_keys": BillerAdapterFactory.registered_keys()}


@app.post("/api/v1/admin/billers", status_code=201, tags=["Admin & Support"], dependencies=[Depends(require_admin)])
def create_biller(payload: BillerCreate, db: Session = Depends(get_db)):
    if db.scalar(select(Biller).where(Biller.code == payload.code.upper())):
        raise HTTPException(status_code=409, detail="Biller code already exists")
    from app.integrations.factory import BillerAdapterFactory

    if payload.adapter_key not in BillerAdapterFactory.registered_keys():
        raise HTTPException(status_code=400, detail="Unknown adapter key; register an adapter in Biller Integration first")
    row = Biller(code=payload.code.upper(), name=payload.name, protocol=payload.protocol, adapter_key=payload.adapter_key, active=payload.active)
    db.add(row)
    db.flush()
    write_audit(db, action="BILLER_CREATED", entity_type="Biller", entity_id=row.id, actor_role="ADMIN", reason=f"Created biller {row.code}")
    db.commit()
    return {"id": row.id, "code": row.code, "name": row.name, "adapter_key": row.adapter_key}


@app.patch("/api/v1/admin/billers/{biller_id}", tags=["Admin & Support"], dependencies=[Depends(require_admin)])
def update_biller(biller_id: str, active: bool | None = None, name: str | None = None, db: Session = Depends(get_db)):
    row = db.get(Biller, biller_id)
    if not row:
        raise HTTPException(status_code=404, detail="Biller not found")
    if active is not None:
        row.active = active
    if name:
        row.name = name
    write_audit(db, action="BILLER_UPDATED", entity_type="Biller", entity_id=row.id, actor_role="ADMIN", reason=f"Updated biller {row.code}")
    db.commit()
    return {"id": row.id, "code": row.code, "name": row.name, "active": row.active}


@app.post("/api/v1/admin/billers/{biller_id}/services", status_code=201, tags=["Admin & Support"], dependencies=[Depends(require_admin)])
def create_service(biller_id: str, payload: ServiceCreate, db: Session = Depends(get_db)):
    if not db.get(Biller, biller_id):
        raise HTTPException(status_code=404, detail="Biller not found")
    if db.scalar(select(BillerService).where(BillerService.code == payload.code)):
        raise HTTPException(status_code=409, detail="Service code already exists")
    row = BillerService(
        biller_id=biller_id,
        code=payload.code.upper(),
        name=payload.name,
        category=payload.category,
        required_fields=payload.required_fields,
        min_amount=money(payload.min_amount),
        max_amount=money(payload.max_amount),
        active=True,
    )
    db.add(row)
    db.flush()
    write_audit(db, action="BILLER_SERVICE_CREATED", entity_type="BillerService", entity_id=row.id, actor_role="ADMIN", reason=f"Created service {row.code}")
    db.commit()
    return service_view(db, row)


@app.patch("/api/v1/admin/services/{service_id}", tags=["Admin & Support"], dependencies=[Depends(require_admin)])
def update_service(service_id: str, payload: ServiceUpdate, db: Session = Depends(get_db)):
    service = db.get(BillerService, service_id)
    if not service:
        raise HTTPException(status_code=404, detail="Service not found")
    updates = payload.model_dump(exclude_unset=True, exclude_none=True)
    if not updates:
        raise HTTPException(status_code=400, detail="At least one service field must be supplied")
    new_min = money(updates.get("min_amount", service.min_amount))
    new_max = money(updates.get("max_amount", service.max_amount))
    if new_min <= 0 or new_max <= 0 or new_min >= new_max:
        raise HTTPException(status_code=400, detail="Service amount bounds must be positive and minimum must be less than maximum")
    for field, value in updates.items():
        setattr(service, field, money(value) if field in {"min_amount", "max_amount"} else value)
    write_audit(db, action="BILLER_SERVICE_UPDATED", entity_type="BillerService", entity_id=service.id, actor_role="ADMIN", reason=f"Updated service fields: {', '.join(sorted(updates))}")
    db.commit()
    return {
        "id": service.id,
        "code": service.code,
        "name": service.name,
        "active": service.active,
        "min_amount": str(service.min_amount),
        "max_amount": str(service.max_amount),
        "required_fields": service.required_fields,
    }


# ---------------------------------- Payments -------------------------------


@app.post("/api/v1/inquiries", status_code=201, tags=["Payments"])
def create_inquiry(payload: InquiryRequest, db: Session = Depends(get_db)):
    if not db.get(Account, payload.account_id):
        raise HTTPException(status_code=404, detail="Account not found")
    try:
        inquiry = run_inquiry(db, account_id=payload.account_id, service_code=payload.service_code.upper(), customer_reference=payload.customer_reference, requested_amount=payload.requested_amount)
    except ValueError as exc:
        fail(exc, 400)  # business-rule problem (unknown/disabled service, amount outside limits, ...)
    except Exception as exc:
        db.rollback()
        service = db.scalar(select(BillerService).where(BillerService.code == payload.service_code.upper()))
        biller = db.get(Biller, service.biller_id) if service else None
        status_code, message = describe_biller_error(exc, biller.name if biller else "The biller")
        raise HTTPException(status_code=status_code, detail=message) from exc
    return {
        "id": inquiry.id,
        "biller_code": inquiry.biller_code,
        "customer_reference": inquiry.customer_reference,
        "bill_amount": str(inquiry.bill_amount),
        "service_fee": str(inquiry.service_fee),
        "total_amount": str(inquiry.total_amount),
        "expires_at": inquiry.expires_at,
    }


@app.get("/api/v1/inquiries/{inquiry_id}", tags=["Payments"])
def get_inquiry(inquiry_id: str, db: Session = Depends(get_db)):
    inquiry = db.get(BillingInquiry, inquiry_id)
    if not inquiry:
        raise HTTPException(status_code=404, detail="Inquiry not found")
    return {
        "id": inquiry.id,
        "account_id": inquiry.account_id,
        "biller_code": inquiry.biller_code,
        "customer_reference": inquiry.customer_reference,
        "bill_amount": str(inquiry.bill_amount),
        "service_fee": str(inquiry.service_fee),
        "total_amount": str(inquiry.total_amount),
        "expires_at": inquiry.expires_at,
    }


@app.post("/api/v1/payments", status_code=201, tags=["Payments"])
def pay_bill(payload: PaymentCreate, db: Session = Depends(get_db)):
    if payload.beneficiary_account_id and not db.get(Account, payload.beneficiary_account_id):
        raise HTTPException(status_code=404, detail="Beneficiary account not found")
    try:
        payment, duplicate = create_payment(
            db,
            payer_account_id=payload.payer_account_id,
            inquiry_id=payload.inquiry_id,
            idempotency_key=payload.idempotency_key,
            beneficiary_account_id=payload.beneficiary_account_id,
        )
    except ValueError as exc:
        fail(exc, 409 if "HTTP 409" in str(exc) else 400)
    return {
        "payment_id": payment.id,
        "payment_reference": payment.payment_reference,
        "status": payment.status,
        "bill_amount": str(payment.bill_amount),
        "service_fee": str(payment.service_fee),
        "total_amount": str(payment.total_amount),
        "duplicate_request": duplicate,
        "message": payment.last_error,
    }


@app.get("/api/v1/payments/{payment_id}", tags=["Payments"])
def get_payment(payment_id: str, db: Session = Depends(get_db)):
    payment = db.get(Payment, payment_id)
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")
    history = db.scalars(select(PaymentStatusHistory).where(PaymentStatusHistory.payment_id == payment.id).order_by(PaymentStatusHistory.created_at)).all()
    return {
        "payment_id": payment.id,
        "payment_reference": payment.payment_reference,
        "status": payment.status,
        "bill_amount": str(payment.bill_amount),
        "service_fee": str(payment.service_fee),
        "total_amount": str(payment.total_amount),
        "retry_count": payment.retry_count,
        "last_error": payment.last_error,
        "history": [
            {
                "from": h.from_status,
                "to": h.to_status,
                "reason": h.reason,
                "created_at": h.created_at,
            }
            for h in history
        ],
    }


@app.get("/api/v1/payments/by-reference/{payment_reference}", tags=["Payments"])
def get_payment_by_reference(payment_reference: str, db: Session = Depends(get_db)):
    payment = db.scalar(select(Payment).where(Payment.payment_reference == payment_reference))
    if not payment:
        raise HTTPException(status_code=404, detail="Payment reference not found")
    return get_payment(payment.id, db)


@app.post("/api/v1/billers/topupnet/callback", tags=["Payments"])
def topupnet_callback(payload: TopUpNetCallback, db: Session = Depends(get_db), x_callback_secret: str | None = Header(default=None)):
    # Only the biller (which knows the shared secret) may settle a payment; otherwise anyone who learns a
    # payment reference could mark it as paid.
    if not x_callback_secret or not hmac.compare_digest(x_callback_secret, settings.topupnet_callback_secret):
        raise HTTPException(status_code=401, detail="Invalid callback secret")
    try:
        processed, payment = handle_topupnet_callback(db, payload.model_dump())
    except ValueError as exc:
        fail(exc, 404 if "not found" in str(exc).lower() else 400)
    return {"accepted": True, "processed": processed, "payment_reference": payment.payment_reference if payment else payload.payment_ref}


@app.post("/api/v1/payments/{payment_id}/refund-requests", status_code=201, tags=["Payments"])
def create_refund_request(payment_id: str, payload: RefundCreate, db: Session = Depends(get_db)):
    try:
        refund = request_refund(db, payment_id, payload.requested_by, payload.reason)
    except ValueError as exc:
        fail(exc)
    return {"refund_request_id": refund.id, "payment_id": refund.payment_id, "status": refund.status, "reason": refund.reason}


@app.post("/api/v1/support/refunds/{refund_id}/approve", tags=["Admin & Support"], dependencies=[Depends(require_admin)])
def approve_refund_request(refund_id: str, payload: RefundDecision, db: Session = Depends(get_db)):
    try:
        refund = approve_refund(db, refund_id, payload.decided_by)
    except ValueError as exc:
        fail(exc, 404)
    payment = db.get(Payment, refund.payment_id)
    return {"refund_request_id": refund.id, "status": refund.status, "payment_status": payment.status, "payment_status_unchanged": True}


@app.post("/api/v1/support/refunds/{refund_id}/reject", tags=["Admin & Support"], dependencies=[Depends(require_admin)])
def reject_refund_request(refund_id: str, payload: RefundDecision, db: Session = Depends(get_db)):
    try:
        refund = reject_refund(db, refund_id, payload.decided_by, payload.reason or "Rejected by support")
    except ValueError as exc:
        fail(exc, 404)
    return {"refund_request_id": refund.id, "status": refund.status}


# ------------------------------- Configuration ----------------------------


@app.get("/api/v1/admin/refunds", tags=["Admin & Support"], dependencies=[Depends(require_admin)])
def list_refund_requests(status: str | None = None, db: Session = Depends(get_db)):
    query = select(RefundRequest).order_by(RefundRequest.created_at.desc()).limit(200)
    if status:
        query = query.where(RefundRequest.status == status.upper())
    rows = db.scalars(query).all()
    payments = {p.id: p for p in db.scalars(select(Payment).where(Payment.id.in_([r.payment_id for r in rows]))).all()} if rows else {}
    return [
        {
            "id": r.id,
            "payment_id": r.payment_id,
            "payment_reference": (payments[r.payment_id].payment_reference if r.payment_id in payments else None),
            "amount": (str(payments[r.payment_id].total_amount) if r.payment_id in payments else None),
            "requested_by": r.requested_by,
            "reason": r.reason,
            "status": r.status,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@app.get("/api/v1/admin/limits", tags=["Admin & Support"], dependencies=[Depends(require_admin)])
def get_runtime_limits(db: Session = Depends(get_db)):
    return list_runtime_settings(db)


@app.put("/api/v1/admin/limits/{setting_key}", tags=["Admin & Support"], dependencies=[Depends(require_admin)])
def put_runtime_limit(setting_key: str, payload: SettingUpdate, db: Session = Depends(get_db)):
    try:
        row = update_runtime_setting(db, setting_key, payload.value)
    except ValueError as exc:
        fail(exc)
    return {"key": row.key, "value": row.value, "description": row.description, "updated_at": row.updated_at}


@app.post("/api/v1/admin/fee-rules", tags=["Admin & Support"], dependencies=[Depends(require_admin)])
def upsert_fee_rule(payload: FeeRuleCreate, db: Session = Depends(get_db)):
    service = db.scalar(select(BillerService).where(BillerService.code == payload.service_code.upper()))
    if not service:
        raise HTTPException(status_code=404, detail="Service not found")
    rule = db.scalar(select(FeeRule).where(FeeRule.service_id == service.id))
    if not rule:
        rule = FeeRule(service_id=service.id)
        db.add(rule)
    for field in ("fee_type", "fixed_amount", "percentage", "minimum_fee", "threshold", "low_tier_fee", "high_tier_fee"):
        value = getattr(payload, field)
        setattr(rule, field, money(value) if field != "fee_type" and field != "percentage" else value)
    write_audit(db, action="FEE_RULE_UPDATED", entity_type="FeeRule", entity_id=rule.id, actor_role="ADMIN", reason=f"Updated fee rule for {service.code}")
    db.commit()
    return {
        "service_code": service.code,
        "fee_type": rule.fee_type,
        "fixed_amount": str(rule.fixed_amount),
        "percentage": str(rule.percentage),
        "minimum_fee": str(rule.minimum_fee),
        "tier_threshold": str(rule.threshold),
        "low_tier_fee": str(rule.low_tier_fee),
        "high_tier_fee": str(rule.high_tier_fee),
    }


@app.get("/api/v1/admin/fee-rules", tags=["Admin & Support"], dependencies=[Depends(require_admin)])
def list_fee_rules(db: Session = Depends(get_db)):
    rules = db.scalars(select(FeeRule)).all()
    return [
        {
            "id": r.id,
            "service_id": r.service_id,
            "fee_type": r.fee_type,
            "fixed_amount": str(r.fixed_amount),
            "percentage": str(r.percentage),
            "minimum_fee": str(r.minimum_fee),
            "threshold": str(r.threshold),
            "low_tier_fee": str(r.low_tier_fee),
            "high_tier_fee": str(r.high_tier_fee),
        }
        for r in rules
    ]


@app.post("/api/v1/admin/promotions", status_code=201, tags=["Admin & Support"], dependencies=[Depends(require_admin)])
def create_promotion(payload: PromotionCreate, db: Session = Depends(get_db)):
    biller = db.scalar(select(Biller).where(Biller.code == payload.biller_code.upper()))
    if not biller:
        raise HTTPException(status_code=404, detail="Biller not found")
    try:
        starts = datetime.fromisoformat(payload.starts_at.replace("Z", "+00:00"))
        ends = datetime.fromisoformat(payload.ends_at.replace("Z", "+00:00"))
    except ValueError as exc:
        fail(exc)
    if ends <= starts:
        raise HTTPException(status_code=400, detail="Promotion end must be after start")
    row = Promotion(biller_id=biller.id, name=payload.name, starts_at=starts, ends_at=ends, active=True)
    db.add(row)
    db.flush()
    write_audit(db, action="PROMOTION_CREATED", entity_type="Promotion", entity_id=row.id, actor_role="ADMIN", reason=f"Created promotion {row.name} for {biller.code}")
    db.commit()
    return {"id": row.id, "biller_code": biller.code, "name": row.name, "starts_at": row.starts_at, "ends_at": row.ends_at}


# --------------------------- Notifications & Reports ----------------------


@app.get("/api/v1/notifications/{account_id}", tags=["Notifications & Reconciliation"])
def list_notifications(account_id: str, db: Session = Depends(get_db)):
    rows = db.scalars(select(NotificationRecord).where(NotificationRecord.account_id == account_id).order_by(NotificationRecord.created_at.desc()).limit(100)).all()
    return [{"id": n.id, "payment_id": n.payment_id, "channel": n.channel, "status": n.status, "attempts": n.attempts, "message": n.message, "last_error": n.last_error} for n in rows]


@app.get("/api/v1/admin/reports/daily-totals", tags=["Notifications & Reconciliation"], dependencies=[Depends(require_admin)])
def daily_totals(db: Session = Depends(get_db)):
    payments = db.scalars(select(Payment)).all()
    return {
        "payment_count": len(payments),
        "completed": sum(1 for p in payments if p.status == PaymentStatus.COMPLETED.value),
        "failed_or_refunded": sum(1 for p in payments if p.status in {PaymentStatus.FAILED.value, PaymentStatus.REFUNDED.value}),
        "fees_earned_egp": str(money(sum((p.service_fee for p in payments if p.status == PaymentStatus.COMPLETED.value), Decimal("0.00")))),
        "commissions_paid_egp": str(money(db.scalar(select(func.coalesce(func.sum(Commission.amount), 0))) or 0)),
        "by_biller": {
            code: {"count": sum(1 for p in payments if p.biller_code == code), "failed": sum(1 for p in payments if p.biller_code == code and p.status in {"FAILED", "REFUNDED"})}
            for code in sorted({p.biller_code for p in payments})
        },
    }


@app.post("/api/v1/admin/reconciliation/upload", status_code=202, tags=["Notifications & Reconciliation"], dependencies=[Depends(require_admin)])
async def upload_settlement(biller_code: str, file: UploadFile = File(...), db: Session = Depends(get_db)):
    biller = db.scalar(select(Biller).where(Biller.code == biller_code.upper()))
    if not biller:
        raise HTTPException(status_code=404, detail="Biller not found")
    raw = await file.read()
    if len(raw) > 10_000_000:
        raise HTTPException(status_code=413, detail="Settlement file exceeds 10 MB")
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
        required = {"payment_reference", "amount", "status"}
        if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
            raise ValueError("CSV must include payment_reference, amount, status columns")
        batch = SettlementBatch(biller_code=biller.code, filename=file.filename or "settlement.csv", status="UPLOADED")
        db.add(batch)
        db.flush()
        count = 0
        for row in reader:
            if not row.get("payment_reference"):
                continue
            db.add(
                SettlementRecord(
                    batch_id=batch.id,
                    payment_reference=row["payment_reference"].strip(),
                    external_reference=row.get("external_reference"),
                    amount=money(Decimal(row["amount"])),
                    biller_status=row["status"].strip().upper(),
                )
            )
            count += 1
        enqueue_event(db, "reconciliation.requested", {"batch_id": batch.id, "biller_code": biller.code})
        write_audit(db, action="SETTLEMENT_FILE_UPLOADED", entity_type="SettlementBatch", entity_id=batch.id, actor_role="ADMIN", reason=f"{count} records")
        db.commit()
    except Exception as exc:
        db.rollback()
        fail(exc)
    return {"batch_id": batch.id, "status": "QUEUED", "records": count, "message": "Reconciliation was queued for the worker"}


@app.get("/api/v1/admin/reconciliation/reports", tags=["Notifications & Reconciliation"], dependencies=[Depends(require_admin)])
def list_reconciliation_reports(db: Session = Depends(get_db)):
    reports = db.scalars(select(ReconciliationReport).order_by(ReconciliationReport.created_at.desc())).all()
    return [{"id": r.id, "batch_id": r.batch_id, "total_records": r.total_records, "matched_records": r.matched_records, "discrepancy_count": r.discrepancy_count, "status": r.status} for r in reports]


@app.get("/api/v1/admin/reconciliation/reports/{report_id}", tags=["Notifications & Reconciliation"], dependencies=[Depends(require_admin)])
def get_reconciliation_report(report_id: str, db: Session = Depends(get_db)):
    report = db.get(ReconciliationReport, report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Reconciliation report not found")
    items = db.scalars(select(ReconciliationItem).where(ReconciliationItem.report_id == report.id)).all()
    return {
        "id": report.id,
        "batch_id": report.batch_id,
        "total_records": report.total_records,
        "matched_records": report.matched_records,
        "discrepancy_count": report.discrepancy_count,
        "items": [
            {
                "payment_reference": i.payment_reference,
                "local_status": i.local_status,
                "biller_status": i.biller_status,
                "discrepancy_type": i.discrepancy_type,
                "review_status": i.review_status,
            }
            for i in items
        ],
    }


@app.get("/api/v1/admin/audit-logs", tags=["Admin & Support"], dependencies=[Depends(require_admin)])
def list_audit_logs(limit: int = 100, db: Session = Depends(get_db)):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(min(limit, 500))).all()
    return [
        {
            "id": r.id,
            "actor_id": r.actor_id,
            "actor_role": r.actor_role,
            "action": r.action,
            "entity_type": r.entity_type,
            "entity_id": r.entity_id,
            "reason": r.reason,
            "created_at": r.created_at,
        }
        for r in rows
    ]
