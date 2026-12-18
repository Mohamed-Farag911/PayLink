from __future__ import annotations

import xml.etree.ElementTree as ET
from decimal import Decimal

import httpx

from app.config import settings
from app.domain.enums import BillerResult
from app.integrations.base import InquiryResult, PaymentResult


class AquaCoAdapter:
    def __init__(self, base_url: str | None = None):
        self.base_url = (base_url or settings.aquaco_base_url).rstrip("/")
        self.timeout = settings.biller_timeout_seconds

    def _request(self, operation: str, fields: dict[str, str]) -> ET.Element:
        root = ET.Element("Envelope")
        body = ET.SubElement(root, "Body")
        action = ET.SubElement(body, operation)
        for key, value in fields.items():
            ET.SubElement(action, key).text = value
        response = httpx.post(
            f"{self.base_url}/aquaco/soap",
            content=ET.tostring(root, encoding="utf-8"),
            headers={"Content-Type": "text/xml"},
            timeout=self.timeout,
        )
        response.raise_for_status()
        return ET.fromstring(response.text)

    def inquire(
        self, customer_reference: str, amount: Decimal | None = None
    ) -> InquiryResult:
        root = self._request("BillInquiry", {"waterAccount": customer_reference})
        bill = root.findtext("./Body/BillInquiryResponse/amount")
        ref = (
            root.findtext("./Body/BillInquiryResponse/inquiryId")
            or customer_reference
        )
        if bill is None:
            raise ValueError("AquaCo response did not contain an amount")
        return InquiryResult(
            Decimal(bill), ref, {"xml": ET.tostring(root, encoding="unicode")}
        )

    def pay(
        self, payment_reference: str, customer_reference: str, amount: Decimal
    ) -> PaymentResult:
        root = self._request(
            "SubmitPayment",
            {
                "paymentId": payment_reference,
                "waterAccount": customer_reference,
                "paymentAmount": str(amount),
            },
        )
        status = root.findtext("./Body/SubmitPaymentResponse/status") or "FAILED"
        provider_ref = root.findtext("./Body/SubmitPaymentResponse/providerReference")
        message = root.findtext("./Body/SubmitPaymentResponse/message")
        return PaymentResult(BillerResult(status), provider_ref, message)

    def lookup(self, payment_reference: str) -> PaymentResult:
        root = self._request("PaymentStatus", {"paymentId": payment_reference})
        status = root.findtext("./Body/PaymentStatusResponse/status") or "UNKNOWN"
        return PaymentResult(
            BillerResult(status),
            root.findtext("./Body/PaymentStatusResponse/providerReference"),
        )
