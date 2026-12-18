from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from app.domain.enums import BillerResult


@dataclass(frozen=True)
class InquiryResult:
    amount: Decimal
    provider_reference: str
    raw: dict


@dataclass(frozen=True)
class PaymentResult:
    outcome: BillerResult
    external_reference: str | None = None
    message: str | None = None


class BillerAdapter(Protocol):
    def inquire(
        self, customer_reference: str, amount: Decimal | None = None
    ) -> InquiryResult: ...

    def pay(
        self, payment_reference: str, customer_reference: str, amount: Decimal
    ) -> PaymentResult: ...

    def lookup(self, payment_reference: str) -> PaymentResult: ...
