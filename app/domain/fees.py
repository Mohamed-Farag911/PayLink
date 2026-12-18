from dataclasses import dataclass
from decimal import Decimal

from app.domain.enums import FeeType
from app.domain.money import money


@dataclass(frozen=True)
class FeeContext:
    bill_amount: Decimal
    fee_type: str
    fixed_amount: Decimal = Decimal("0.00")
    percentage: Decimal = Decimal("0.00")
    minimum_fee: Decimal = Decimal("0.00")
    threshold: Decimal = Decimal("200.00")
    low_tier_fee: Decimal = Decimal("2.00")
    high_tier_fee: Decimal = Decimal("4.00")
    promotion_active: bool = False


class FeeStrategy:
    def calculate(self, context: FeeContext) -> Decimal:
        raise NotImplementedError


class FixedFeeStrategy(FeeStrategy):
    def calculate(self, context: FeeContext) -> Decimal:
        return money(0 if context.promotion_active else context.fixed_amount)


class PercentageFeeStrategy(FeeStrategy):
    def calculate(self, context: FeeContext) -> Decimal:
        if context.promotion_active:
            return money(0)
        return max(money(context.bill_amount * context.percentage / Decimal("100")), money(context.minimum_fee))


class TieredFeeStrategy(FeeStrategy):
    def calculate(self, context: FeeContext) -> Decimal:
        if context.promotion_active:
            return money(0)
        return money(context.low_tier_fee if context.bill_amount <= context.threshold else context.high_tier_fee)


class FeeStrategyFactory:
    _strategies: dict[str, FeeStrategy] = {
        FeeType.FIXED.value: FixedFeeStrategy(),
        FeeType.PERCENTAGE.value: PercentageFeeStrategy(),
        FeeType.TIERED.value: TieredFeeStrategy(),
    }

    @classmethod
    def calculate(cls, context: FeeContext) -> Decimal:
        try:
            return cls._strategies[context.fee_type].calculate(context)
        except KeyError as exc:
            raise ValueError(f"Unsupported fee type: {context.fee_type}") from exc
