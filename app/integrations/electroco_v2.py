"""ElectroCo API v2 adapter. The v2 contract is isolated in this integration module."""
from __future__ import annotations

import hashlib
import hmac
import json
from decimal import Decimal

import httpx

from app.config import settings
from app.domain.enums import BillerResult
from app.domain.money import from_piasters, to_piasters
from app.integrations.base import InquiryResult, PaymentResult


class ElectroCoV2Adapter:
    def __init__(self, base_url: str | None = None, api_key: str | None = None):
        self.base_url = (base_url or settings.electroco_base_url).rstrip("/")
        self.api_key = api_key or settings.electroco_api_key
        self.timeout = settings.biller_timeout_seconds

    def _signature(self, payload: dict) -> str:
        canonical = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
        return hmac.new(self.api_key.encode(), canonical, hashlib.sha256).hexdigest()

    def _post(self, path: str, payload: dict) -> dict:
        signature = self._signature(payload)
        response = httpx.post(
            f"{self.base_url}{path}",
            json=payload,
            headers={"X-Request-Signature": signature},
            timeout=self.timeout,
        )
        response.raise_for_status()
        return response.json()

    def inquire(
        self, customer_reference: str, amount: Decimal | None = None
    ) -> InquiryResult:
        result = self._post(
            "/electroco/v2/inquiries", {"meter_ref": customer_reference}
        )
        return InquiryResult(
            amount=from_piasters(int(result["bill_amount_piasters"])),
            provider_reference=str(result["inquiry_reference"]),
            raw=result,
        )

    def pay(
        self, payment_reference: str, customer_reference: str, amount: Decimal
    ) -> PaymentResult:
        result = self._post(
            "/electroco/v2/payments",
            {
                "payment_ref": payment_reference,
                "meter_ref": customer_reference,
                "amount_piasters": to_piasters(amount),
            },
        )
        return PaymentResult(
            outcome=BillerResult(result.get("status", "FAILED")),
            external_reference=result.get("provider_reference"),
            message=result.get("message"),
        )

    def lookup(self, payment_reference: str) -> PaymentResult:
        response = httpx.get(
            f"{self.base_url}/electroco/v2/payments/{payment_reference}",
            timeout=self.timeout,
        )
        if response.status_code == 404:
            return PaymentResult(
                BillerResult.UNKNOWN, message="No final ElectroCo status"
            )
        response.raise_for_status()
        data = response.json()
        return PaymentResult(
            BillerResult(data.get("status", "UNKNOWN")),
            data.get("provider_reference"),
            data.get("message"),
        )
