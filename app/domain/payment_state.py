from app.domain.enums import PaymentStatus

ALLOWED_TRANSITIONS: dict[PaymentStatus, set[PaymentStatus]] = {
    PaymentStatus.INITIATED: {PaymentStatus.FUNDS_HELD, PaymentStatus.REJECTED},
    PaymentStatus.FUNDS_HELD: {PaymentStatus.SENT_TO_BILLER},
    PaymentStatus.SENT_TO_BILLER: {
        PaymentStatus.COMPLETED,
        PaymentStatus.FAILED,
        PaymentStatus.UNKNOWN,
    },
    PaymentStatus.UNKNOWN: {PaymentStatus.COMPLETED, PaymentStatus.FAILED},
    PaymentStatus.FAILED: {PaymentStatus.REFUNDED},
    PaymentStatus.COMPLETED: set(),
    PaymentStatus.REJECTED: set(),
    PaymentStatus.REFUNDED: set(),
}


class PaymentStateMachine:
    @staticmethod
    def transition(
        current: str | PaymentStatus, target: str | PaymentStatus
    ) -> PaymentStatus:
        source = PaymentStatus(current)
        destination = PaymentStatus(target)
        if destination not in ALLOWED_TRANSITIONS[source]:
            raise ValueError(
                f"Illegal payment transition: {source.value} -> {destination.value}"
            )
        return destination
