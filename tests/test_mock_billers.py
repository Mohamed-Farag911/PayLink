"""The AquaCo mock must accept a raw SOAP-style XML body and answer with text/xml."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from fastapi.testclient import TestClient

from mocks.main import app as mock_app


def test_aquaco_inquiry_accepts_raw_xml_and_returns_xml(monkeypatch):
    monkeypatch.setenv("AQUACO_MIN_DELAY_SECONDS", "0")
    monkeypatch.setenv("AQUACO_MAX_DELAY_SECONDS", "0")
    client = TestClient(mock_app)
    r = client.post("/aquaco/soap", content="<Envelope><Body><BillInquiry><waterAccount>mm</waterAccount></BillInquiry></Body></Envelope>", headers={"Content-Type": "text/xml"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/xml")
    assert ET.fromstring(r.text).findtext("./Body/BillInquiryResponse/amount") == "200.00"


def test_aquaco_is_slower_than_electroco_by_default(monkeypatch):
    """Student Brief 2.4: AquaCo answers in 2 to 4 seconds."""
    delays = []

    async def fake_sleep(seconds):
        delays.append(seconds)

    monkeypatch.delenv("AQUACO_MIN_DELAY_SECONDS", raising=False)
    monkeypatch.delenv("AQUACO_MAX_DELAY_SECONDS", raising=False)
    monkeypatch.setattr("mocks.main.asyncio.sleep", fake_sleep)
    TestClient(mock_app).post("/aquaco/soap", content="<Envelope><Body><BillInquiry><waterAccount>x</waterAccount></BillInquiry></Body></Envelope>")
    assert len(delays) == 1 and 2 <= delays[0] <= 4
