from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import random
import xml.etree.ElementTree as ET
from decimal import Decimal

import httpx
from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring as safe_fromstring
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request, Response

app = FastAPI(title="PayLink Mock Billers", version="2.0.0")
API_KEY = os.getenv("ELECTROCO_API_KEY", "local-electroco-key")
PAYMENTS: dict[str, dict] = {}


def signature(payload: dict) -> str:
    canonical = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    return hmac.new(API_KEY.encode(), canonical, hashlib.sha256).hexdigest()


def xml_response(operation: str, fields: dict[str, str]) -> Response:
    root = ET.Element("Envelope")
    body = ET.SubElement(root, "Body")
    response = ET.SubElement(body, operation)
    for key, value in fields.items():
        ET.SubElement(response, key).text = value
    return Response(
        content=ET.tostring(root, encoding="unicode"), media_type="text/xml"
    )


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "mock_billers": ["ElectroCo v2", "AquaCo SOAP", "TopUpNet async"],
    }


@app.post("/electroco/v2/inquiries")
async def electroco_inquiry(
    payload: dict, x_request_signature: str | None = Header(default=None)
):
    if not x_request_signature or not hmac.compare_digest(
        signature(payload), x_request_signature
    ):
        raise HTTPException(status_code=401, detail="Invalid request signature")
    meter_ref = payload.get("meter_ref", "")
    return {
        "inquiry_reference": f"E-INQ-{meter_ref}",
        "bill_amount_piasters": 35000,
        "currency": "EGP",
    }


@app.post("/electroco/v2/payments")
async def electroco_payment(
    payload: dict, x_request_signature: str | None = Header(default=None)
):
    if not x_request_signature or not hmac.compare_digest(
        signature(payload), x_request_signature
    ):
        raise HTTPException(status_code=401, detail="Invalid request signature")
    payment_ref = payload.get("payment_ref", "")
    meter_ref = payload.get("meter_ref", "")
    if meter_ref.upper().startswith("SLOW"):
        await asyncio.sleep(12)
    if meter_ref.upper().startswith(("FAIL", "REFUSE")):
        result = {
            "status": "FAILED",
            "provider_reference": f"E-FAIL-{payment_ref}",
            "message": "ElectroCo rejected the meter reference",
        }
    else:
        result = {
            "status": "SUCCESS",
            "provider_reference": f"E-PAY-{payment_ref}",
            "message": "Payment accepted",
        }
    PAYMENTS[payment_ref] = result
    return result


@app.get("/electroco/v2/payments/{payment_ref}")
def electroco_status(payment_ref: str):
    if payment_ref not in PAYMENTS:
        raise HTTPException(status_code=404, detail="Payment is not known to ElectroCo")
    return PAYMENTS[payment_ref]


@app.post("/aquaco/soap")
async def aquaco_soap(request: Request):
    body = (await request.body()).decode("utf-8", errors="replace")
    if "<!DOCTYPE" in body.upper():
        raise HTTPException(
            status_code=400, detail="Document type declarations are not allowed"
        )
    try:
        root = safe_fromstring(body)
    except (ET.ParseError, DefusedXmlException) as exc:
        raise HTTPException(status_code=400, detail="Malformed SOAP-style XML") from exc
    operation = next(
        (
            element
            for element in root.iter()
            if element.tag in {"BillInquiry", "SubmitPayment", "PaymentStatus"}
        ),
        None,
    )
    if operation is None:
        raise HTTPException(status_code=400, detail="Unknown SOAP operation")
    fields = {child.tag: child.text or "" for child in operation}
    if operation.tag in {"BillInquiry", "SubmitPayment"}:
        # AquaCo is slower than ElectroCo: 2 to 4 seconds (Student Brief 2.4).
        # Override with AQUACO_*_DELAY_SECONDS.
        await asyncio.sleep(
            random.uniform(
                float(os.getenv("AQUACO_MIN_DELAY_SECONDS", "2")),
                float(os.getenv("AQUACO_MAX_DELAY_SECONDS", "4")),
            )
        )
    if operation.tag == "BillInquiry":
        return xml_response("BillInquiryResponse", {
            "amount": "200.00",
            "inquiryId": f"A-INQ-{fields.get('waterAccount', '')}",
        })
    if operation.tag == "SubmitPayment":
        payment_id = fields.get("paymentId", "")
        ref = fields.get("waterAccount", "")
        amount = Decimal(fields.get("paymentAmount", "0"))
        if ref.upper().startswith(("FAIL", "REFUSE")) or amount > Decimal("200.00"):
            result = {
                "status": "FAILED",
                "providerReference": f"A-FAIL-{payment_id}",
                "message": "AquaCo error ACQ-402: refused amount or account",
            }
        else:
            result = {
                "status": "SUCCESS",
                "providerReference": f"A-PAY-{payment_id}",
                "message": "AquaCo payment confirmed",
            }
        PAYMENTS[payment_id] = result
        return xml_response("SubmitPaymentResponse", result)
    payment_id = fields.get("paymentId", "")
    result = PAYMENTS.get(payment_id, {"status": "UNKNOWN", "providerReference": ""})
    return xml_response("PaymentStatusResponse", result)


async def _send_callback(callback_url: str, payload: dict):
    await asyncio.sleep(1.5)
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            await client.post(
                callback_url,
                json=payload,
                headers={
                    "X-Callback-Secret": os.getenv(
                        "TOPUPNET_CALLBACK_SECRET", "local-topupnet-callback-secret"
                    )
                },
            )
    except httpx.HTTPError:
        # Callback delivery is deliberately best-effort in this mock. The test/demo
        # can replay it.
        return


@app.post("/topupnet/payments")
def topupnet_payment(payload: dict, background_tasks: BackgroundTasks):
    payment_ref = payload["payment_ref"]
    provider_ref = f"T-PAY-{payment_ref}"
    fail = str(payload.get("phone_number", "")).endswith("0000")
    callback = {
        "callback_id": f"TOPUP-CB-{payment_ref}",
        "payment_ref": payment_ref,
        "status": "FAILED" if fail else "SUCCESS",
        "provider_reference": provider_ref,
        "reason": "TopUpNet rejected the top-up" if fail else None,
    }
    PAYMENTS[payment_ref] = callback
    background_tasks.add_task(_send_callback, payload["callback_url"], callback)
    return {
        "status": "ACCEPTED",
        "provider_reference": provider_ref,
        "message": "Accepted; final result will be sent by callback",
    }


@app.get("/topupnet/payments/{payment_ref}")
def topupnet_status(payment_ref: str):
    result = PAYMENTS.get(payment_ref)
    if not result:
        raise HTTPException(status_code=404, detail="TopUpNet payment not found")
    return {
        "status": result["status"],
        "provider_reference": result.get("provider_reference"),
        "message": result.get("reason"),
    }


@app.post("/topupnet/callbacks/replay/{payment_ref}")
def replay_topupnet_callback(payment_ref: str, callback_url: str = "http://api:8000/api/v1/billers/topupnet/callback"):
    payload = PAYMENTS.get(payment_ref)
    if not payload:
        raise HTTPException(status_code=404, detail="TopUpNet payment not found")
    return {
        "replay": "not sent",
        "callback": payload,
        "note": (
            "Use the callback URL to POST this identical payload twice "
            "for idempotency testing."
        ),
    }
