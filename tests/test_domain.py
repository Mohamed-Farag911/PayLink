from decimal import Decimal

import pytest

from app.domain.fees import FeeContext, FeeStrategyFactory
from app.domain.payment_state import PaymentStateMachine
from app.domain.enums import PaymentStatus
from app.domain.money import from_piasters, money, to_piasters


def test_exact_money_and_piasters_conversion():
    assert money("1.005") == Decimal("1.01")
    assert to_piasters(Decimal("350.00")) == 35000
    assert from_piasters(35000) == Decimal("350.00")


def test_fixed_electricity_fee_and_promotion():
    normal = FeeContext(bill_amount=Decimal("350"), fee_type="FIXED", fixed_amount=Decimal("2.50"))
    promo = FeeContext(bill_amount=Decimal("350"), fee_type="FIXED", fixed_amount=Decimal("2.50"), promotion_active=True)
    assert FeeStrategyFactory.calculate(normal) == Decimal("2.50")
    assert FeeStrategyFactory.calculate(promo) == Decimal("0.00")


def test_mobile_percentage_minimum_fee():
    small = FeeContext(bill_amount=Decimal("20"), fee_type="PERCENTAGE", percentage=Decimal("1.5"), minimum_fee=Decimal("1"))
    high = FeeContext(bill_amount=Decimal("200"), fee_type="PERCENTAGE", percentage=Decimal("1.5"), minimum_fee=Decimal("1"))
    assert FeeStrategyFactory.calculate(small) == Decimal("1.00")
    assert FeeStrategyFactory.calculate(high) == Decimal("3.00")


def test_tiered_internet_fee():
    low = FeeContext(bill_amount=Decimal("200"), fee_type="TIERED", threshold=Decimal("200"), low_tier_fee=Decimal("2"), high_tier_fee=Decimal("4"))
    high = FeeContext(bill_amount=Decimal("200.01"), fee_type="TIERED", threshold=Decimal("200"), low_tier_fee=Decimal("2"), high_tier_fee=Decimal("4"))
    assert FeeStrategyFactory.calculate(low) == Decimal("2.00")
    assert FeeStrategyFactory.calculate(high) == Decimal("4.00")


def test_payment_state_machine_rejects_completed_to_refunded():
    with pytest.raises(ValueError, match="Illegal payment transition"):
        PaymentStateMachine.transition(PaymentStatus.COMPLETED, PaymentStatus.REFUNDED)


def test_payment_state_machine_allows_failed_to_refunded():
    assert PaymentStateMachine.transition(PaymentStatus.FAILED, PaymentStatus.REFUNDED) == PaymentStatus.REFUNDED
