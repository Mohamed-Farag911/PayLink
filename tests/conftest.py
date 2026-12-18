from __future__ import annotations

from decimal import Decimal
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.integrations.base import InquiryResult, PaymentResult
from app.integrations.factory import BillerAdapterFactory
from app.domain.enums import BillerResult
from app.main import app
from app.models import Biller, BillerService, FeeRule


class FakeElectroCoAdapter:
    def inquire(self, customer_reference, amount=None):
        return InquiryResult(Decimal("350.00"), f"I-{customer_reference}", {})

    def pay(self, payment_reference, customer_reference, amount):
        import httpx

        if customer_reference.upper().startswith("SLOW"):
            raise httpx.TimeoutException("simulated 12-second biller response")
        if customer_reference.upper().startswith(("FAIL", "REFUSE")):
            return PaymentResult(BillerResult.FAILED, "E-FAIL", "ElectroCo refused payment")
        return PaymentResult(BillerResult.SUCCESS, "E-OK", "Paid")

    def lookup(self, payment_reference):
        return PaymentResult(BillerResult.UNKNOWN, message="Still unknown")


class FakeAquaCoAdapter:
    def inquire(self, customer_reference, amount=None):
        return InquiryResult(Decimal("200.00"), f"A-{customer_reference}", {})

    def pay(self, payment_reference, customer_reference, amount):
        if customer_reference.upper().startswith(("FAIL", "REFUSE")) or amount > Decimal("200.00"):
            return PaymentResult(BillerResult.FAILED, "A-FAIL", "AquaCo error ACQ-402")
        return PaymentResult(BillerResult.SUCCESS, "A-OK", "Paid")

    def lookup(self, payment_reference):
        return PaymentResult(BillerResult.UNKNOWN)


class FakeTopUpNetAdapter:
    def inquire(self, customer_reference, amount=None):
        return InquiryResult(Decimal(amount or "50.00"), f"T-INQ-{customer_reference}", {})

    def pay(self, payment_reference, customer_reference, amount):
        return PaymentResult(BillerResult.ACCEPTED, f"T-{payment_reference}", "Accepted")

    def lookup(self, payment_reference):
        return PaymentResult(BillerResult.UNKNOWN)


@pytest.fixture()
def db_session(tmp_path):
    test_database_url = os.getenv("TEST_DATABASE_URL")
    if test_database_url:
        engine = create_engine(test_database_url, pool_pre_ping=True)
    else:
        db_path = tmp_path / "paylink-test.db"
        engine = create_engine(
            f"sqlite:///{db_path}",
            connect_args={"check_same_thread": False, "timeout": 30},
            pool_pre_ping=True,
        )
    # CI uses a shared PostgreSQL service; clear the project schema per test so
    # every test remains isolated just like the temporary SQLite test database.
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    try:
        yield TestSession
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture()
def client(db_session):
    def override_get_db():
        db = db_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    BillerAdapterFactory.register("electroco_v2", FakeElectroCoAdapter)
    BillerAdapterFactory.register("aquaco_soap", FakeAquaCoAdapter)
    BillerAdapterFactory.register("topupnet_async", FakeTopUpNetAdapter)
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def seeded(client, db_session):
    with db_session() as db:
        definitions = [
            ("ELECTROCO", "ElectroCo", "REST_JSON_V2", "electroco_v2", "ELECTRICITY", "Electricity", "FIXED"),
            ("AQUACO", "AquaCo", "SOAP_XML", "aquaco_soap", "WATER", "Water", "FIXED"),
            ("TOPUPNET", "TopUpNet", "REST_ASYNC", "topupnet_async", "MOBILE_TOPUP", "Mobile Top-up", "PERCENTAGE"),
        ]
        for code, name, protocol, adapter, service_code, service_name, fee_type in definitions:
            biller = Biller(code=code, name=name, protocol=protocol, adapter_key=adapter, active=True)
            db.add(biller)
            db.flush()
            service = BillerService(
                biller_id=biller.id,
                code=service_code,
                name=service_name,
                category=service_code,
                required_fields={"reference": "string"},
                min_amount=Decimal("5.00"),
                max_amount=Decimal("10000.00"),
                active=True,
            )
            db.add(service)
            db.flush()
            if fee_type == "FIXED":
                db.add(FeeRule(service_id=service.id, fee_type="FIXED", fixed_amount=Decimal("2.50")))
            else:
                db.add(FeeRule(service_id=service.id, fee_type="PERCENTAGE", percentage=Decimal("1.5"), minimum_fee=Decimal("1.00")))
        db.commit()
    return client


def register_account(client, phone="+201000000001", account_type="CUSTOMER"):
    response = client.post("/api/v1/accounts", json={"account_type": account_type, "full_name": "PayLink Test User", "phone_number": phone})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def topup(client, account_id, amount="1000.00"):
    response = client.post(f"/api/v1/wallets/{account_id}/topups", json={"amount": amount, "method": "SIMULATED_CARD"})
    assert response.status_code == 201, response.text


def create_inquiry(client, account_id, service_code="ELECTRICITY", reference="METER-123", amount=None):
    payload = {"account_id": account_id, "service_code": service_code, "customer_reference": reference}
    if amount is not None:
        payload["requested_amount"] = amount
    response = client.post("/api/v1/inquiries", json=payload)
    assert response.status_code == 201, response.text
    return response.json()
