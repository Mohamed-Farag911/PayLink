from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AccountCreate(BaseModel):
    account_type: Literal["CUSTOMER", "AGENT"] = "CUSTOMER"
    full_name: str = Field(min_length=2, max_length=160)
    phone_number: str = Field(min_length=7, max_length=32)
    email: str | None = None


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    account_type: str
    full_name: str
    phone_number: str
    email: str | None
    verification_level: str
    status: str


class TopUpRequest(BaseModel):
    amount: Decimal
    method: Literal["SIMULATED_CARD", "AGENT_CASH"]


class InquiryRequest(BaseModel):
    account_id: str
    service_code: str
    customer_reference: str
    requested_amount: Decimal | None = None


class PaymentCreate(BaseModel):
    payer_account_id: str
    inquiry_id: str
    idempotency_key: str = Field(min_length=1, max_length=128)
    beneficiary_account_id: str | None = None


class BillerCreate(BaseModel):
    code: str
    name: str
    protocol: str
    adapter_key: str
    active: bool = True


class ServiceCreate(BaseModel):
    code: str
    name: str
    category: str
    required_fields: dict = Field(default_factory=dict)
    min_amount: Decimal = Decimal("5.00")
    max_amount: Decimal = Decimal("10000.00")


class FeeRuleCreate(BaseModel):
    service_code: str
    fee_type: Literal["FIXED", "PERCENTAGE", "TIERED"]
    fixed_amount: Decimal = Decimal("0.00")
    percentage: Decimal = Decimal("0.00")
    minimum_fee: Decimal = Decimal("0.00")
    threshold: Decimal = Decimal("200.00")
    low_tier_fee: Decimal = Decimal("2.00")
    high_tier_fee: Decimal = Decimal("4.00")


class PromotionCreate(BaseModel):
    biller_code: str
    name: str
    starts_at: str
    ends_at: str


class RefundCreate(BaseModel):
    requested_by: str
    reason: str = Field(min_length=3, max_length=255)


class RefundDecision(BaseModel):
    decided_by: str
    reason: str | None = None


class TopUpNetCallback(BaseModel):
    callback_id: str
    payment_ref: str
    status: Literal["SUCCESS", "FAILED"]
    provider_reference: str | None = None
    reason: str | None = None


class ServiceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    category: str | None = Field(default=None, min_length=2, max_length=40)
    required_fields: dict | None = None
    min_amount: Decimal | None = None
    max_amount: Decimal | None = None
    active: bool | None = None


class SettingUpdate(BaseModel):
    value: str = Field(min_length=1, max_length=128)
