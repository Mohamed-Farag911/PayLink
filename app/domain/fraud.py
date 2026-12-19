from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.enums import AccountStatus, PaymentStatus, VerificationLevel
from app.domain.money import money
from app.models import Account, Payment
from app.services.runtime_config import get_runtime_decimal, get_runtime_int

CAIRO = ZoneInfo("Africa/Cairo")


@dataclass(frozen=True)
class FraudContext:
    account: Account
    bill_amount: Decimal
    total_amount: Decimal
    now: datetime
    current_payment_id: str | None = None


class FraudRule:
    def __init__(self, next_rule: "FraudRule | None" = None):
        self.next_rule = next_rule

    def check(self, db: Session, context: FraudContext) -> str | None:
        reason = self._check(db, context)
        if reason:
            return reason
        return self.next_rule.check(db, context) if self.next_rule else None

    def _check(self, db: Session, context: FraudContext) -> str | None:
        raise NotImplementedError


class AccountRule(FraudRule):
    def _check(self, db: Session, context: FraudContext) -> str | None:
        account = context.account
        if account.status == AccountStatus.BLOCKED.value:
            blocked_until = account.blocked_until
            if blocked_until is not None and blocked_until.tzinfo is None:
                blocked_until = blocked_until.replace(tzinfo=timezone.utc)
            if account.manual_block or blocked_until is None or blocked_until > context.now:
                return "Account is blocked"
            account.status = AccountStatus.ACTIVE.value
            account.blocked_until = None
        return None


class AmountRule(FraudRule):
    def _check(self, db: Session, context: FraudContext) -> str | None:
        minimum = get_runtime_decimal(db, "minimum_single_payment_egp")
        maximum = get_runtime_decimal(db, "maximum_single_payment_egp")
        if context.bill_amount < minimum or context.bill_amount > maximum:
            return f"Payment amount must be between {minimum:.2f} and {maximum:.2f} EGP"
        return None


class DailyLimitRule(FraudRule):
    def _check(self, db: Session, context: FraudContext) -> str | None:
        account = context.account
        if account.account_type == "AGENT":
            limit = money(get_runtime_decimal(db, "agent_daily_limit_egp"))
        elif account.verification_level == VerificationLevel.VERIFIED.value:
            limit = money(get_runtime_decimal(db, "verified_daily_limit_egp"))
        else:
            limit = money(get_runtime_decimal(db, "basic_daily_limit_egp"))
        local_now = context.now.astimezone(CAIRO)
        start_local = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
        start_utc = start_local.astimezone(timezone.utc)
        used = db.scalar(
            select(func.coalesce(func.sum(Payment.total_amount), 0)).where(
                Payment.payer_account_id == account.id,
                Payment.created_at >= start_utc,
                Payment.status.in_(
                    [
                        PaymentStatus.FUNDS_HELD.value,
                        PaymentStatus.SENT_TO_BILLER.value,
                        PaymentStatus.UNKNOWN.value,
                        PaymentStatus.COMPLETED.value,
                    ]
                ),
            )
        ) or Decimal("0")
        if money(used) + context.total_amount > limit:
            return f"Daily payment limit exceeded ({limit} EGP)"
        return None


class VelocityRule(FraudRule):
    def _check(self, db: Session, context: FraudContext) -> str | None:
        account_id = context.account.id
        allowed_prior_payments = get_runtime_int(db, "velocity_max_payments")
        window_seconds = get_runtime_int(db, "velocity_window_seconds")
        block_minutes = get_runtime_int(db, "velocity_block_minutes")
        cutoff = context.now - timedelta(seconds=window_seconds)
        count = (
            db.scalar(
                select(func.count(Payment.id)).where(
                    Payment.payer_account_id == account_id,
                    Payment.created_at >= cutoff,
                    Payment.id != (context.current_payment_id or ""),
                )
            )
            or 0
        )
        if count >= allowed_prior_payments:
            account = db.get(Account, account_id)
            account.status = AccountStatus.BLOCKED.value
            account.blocked_until = context.now + timedelta(minutes=block_minutes)
            return f"Velocity limit exceeded: more than {allowed_prior_payments} payment attempts in {window_seconds} seconds; account temporarily blocked for {block_minutes} minutes"
        return None


def build_fraud_chain() -> FraudRule:
    return AccountRule(AmountRule(DailyLimitRule(VelocityRule())))
