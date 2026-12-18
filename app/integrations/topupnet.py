from __future__ import annotations

from decimal import Decimal

import httpx

from app.config import settings
from app.domain.enums import BillerResult
from app.integrations.base import InquiryResult, PaymentResult


class TopUpNetAdapter:
    def __init__(self, base_url: str | None = None, callback_url: str | None = None):
        self.base_url = (base_url or settings.topupnet_base_url).rstrip("/")
        self.callback_url = callback_url or settings.topupnet_callback_url
        self.timeout = settings.biller_timeout_seconds

    def inquire(
        self, customer_reference: str, amount: Decimal | None = None
    ) -> InquiryResult:
        if amount is None:
            raise ValueError(
                "TopUpNet requires the customer to specify a top-up amount"
            )
        return InquiryResult(
            amount, f"TOPUP-INQ-{customer_reference}", {"phone": customer_reference}
        )

    def pay(
        self, payment_reference: str, customer_reference: str, amount: Decimal
    ) -> PaymentResult:
        response = httpx.post(
            f"{self.base_url}/topupnet/payments",
            json={
                "payment_ref": payment_reference,
                "phone_number": customer_reference,
                "amount": str(amount),
                "callback_url": self.callback_url,
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        body = response.json()
        return PaymentResult(
            BillerResult(body.get("status", "ACCEPTED")),
            body.get("provider_reference"),
            body.get("message"),
        )

    def lookup(self, payment_reference: str) -> PaymentResult:
        response = httpx.get(
            f"{self.base_url}/topupnet/payments/{payment_reference}",
            timeout=self.timeout,
        )
        if response.status_code == 404:
            return PaymentResult(BillerResult.UNKNOWN)
        response.raise_for_status()
        body = response.json()
        return PaymentResult(
            BillerResult(body.get("status", "UNKNOWN")),
            body.get("provider_reference"),
            body.get("message"),
        )
