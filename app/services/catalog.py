from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.fees import FeeContext, FeeStrategyFactory
from app.domain.money import money
from app.integrations.factory import BillerAdapterFactory
from app.models import Biller, BillerService, BillingInquiry, FeeRule, Promotion
from app.services.ledger import write_audit


def active_promotion(db: Session, biller_id: str, now: datetime) -> bool:
    rows = db.scalars(select(Promotion).where(Promotion.biller_id == biller_id, Promotion.active.is_(True))).all()
    for row in rows:
        start = row.starts_at
        end = row.ends_at
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)
        if start <= now <= end:
            return True
    return False


def calculate_service_fee(db: Session, service: BillerService, bill_amount: Decimal, now: datetime | None = None) -> Decimal:
    rule = db.scalar(select(FeeRule).where(FeeRule.service_id == service.id))
    if not rule:
        raise ValueError("Fee rule is not configured for this service")
    biller = db.get(Biller, service.biller_id)
    promo = active_promotion(db, service.biller_id, now or datetime.now(timezone.utc))
    context = FeeContext(
        bill_amount=money(bill_amount),
        fee_type=rule.fee_type,
        fixed_amount=money(rule.fixed_amount),
        percentage=Decimal(rule.percentage),
        minimum_fee=money(rule.minimum_fee),
        threshold=money(rule.threshold),
        low_tier_fee=money(rule.low_tier_fee),
        high_tier_fee=money(rule.high_tier_fee),
        promotion_active=promo,
    )
    if not biller or not biller.active or not service.active:
        raise ValueError("Biller or service is disabled")
    return FeeStrategyFactory.calculate(context)


def run_inquiry(
    db: Session,
    *,
    account_id: str,
    service_code: str,
    customer_reference: str,
    requested_amount: Decimal | None = None,
) -> BillingInquiry:
    service = db.scalar(select(BillerService).where(BillerService.code == service_code.upper()))
    if not service:
        raise ValueError("Biller service not found")
    biller = db.get(Biller, service.biller_id)
    if not service.active or not biller or not biller.active:
        raise ValueError("Biller service is unavailable")
    if not customer_reference or len(customer_reference) > 128:
        raise ValueError("Customer reference is invalid")
    required_fields = service.required_fields or {}
    if "amount" in required_fields and requested_amount is None:
        raise ValueError("This service requires a requested amount")
    adapter = BillerAdapterFactory.create(biller.adapter_key)
    result = adapter.inquire(customer_reference, requested_amount)
    bill_amount = money(result.amount)
    if bill_amount < money(service.min_amount) or bill_amount > money(service.max_amount):
        raise ValueError("Biller inquiry amount is outside configured service bounds")
    fee = calculate_service_fee(db, service, bill_amount)
    inquiry = BillingInquiry(
        account_id=account_id,
        service_id=service.id,
        biller_code=biller.code,
        customer_reference=customer_reference,
        bill_amount=bill_amount,
        service_fee=fee,
        total_amount=money(bill_amount + fee),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
    )
    db.add(inquiry)
    db.flush()
    write_audit(db, action="BILL_INQUIRY_CREATED", entity_type="BillingInquiry", entity_id=inquiry.id, actor_id=account_id, actor_role="CUSTOMER")
    db.commit()
    db.refresh(inquiry)
    return inquiry


def service_view(db: Session, service: BillerService) -> dict:
    biller = db.get(Biller, service.biller_id)
    rule = db.scalar(select(FeeRule).where(FeeRule.service_id == service.id))
    return {
        "id": service.id,
        "code": service.code,
        "name": service.name,
        "category": service.category,
        "required_fields": service.required_fields,
        "min_amount": str(service.min_amount),
        "max_amount": str(service.max_amount),
        "active": service.active,
        "biller_code": biller.code if biller else None,
        "fee_type": rule.fee_type if rule else None,
    }
