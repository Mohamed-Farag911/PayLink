from __future__ import annotations

from decimal import Decimal

from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from app.domain.money import ZERO, money
from app.models import Account, AuditLog, LedgerEntry, Wallet


def wallet_balances(db: Session, wallet: Wallet) -> tuple[Decimal, Decimal]:
    available = (
        db.scalar(
            select(func.coalesce(func.sum(LedgerEntry.available_delta), 0)).where(
                LedgerEntry.wallet_id == wallet.id
            )
        )
        or ZERO
    )
    held = (
        db.scalar(
            select(func.coalesce(func.sum(LedgerEntry.held_delta), 0)).where(
                LedgerEntry.wallet_id == wallet.id
            )
        )
        or ZERO
    )
    return money(available), money(held)


def append_ledger(
    db: Session,
    wallet: Wallet,
    *,
    entry_type: str,
    amount: Decimal,
    available_delta: Decimal,
    held_delta: Decimal,
    reference: str,
    description: str,
    payment_id: str | None = None,
) -> LedgerEntry:
    entry = LedgerEntry(
        wallet_id=wallet.id,
        payment_id=payment_id,
        entry_type=entry_type,
        amount=money(amount),
        available_delta=money(available_delta),
        held_delta=money(held_delta),
        reference=reference,
        description=description,
    )
    db.add(entry)
    db.flush()
    write_audit(
        db,
        action="LEDGER_ENTRY_CREATED",
        entity_type="LedgerEntry",
        entity_id=entry.id,
        actor_role="SYSTEM",
        reason=f"{entry.entry_type}: {entry.description}",
    )
    available, held = wallet_balances(db, wallet)
    if available < ZERO or held < ZERO:
        raise ValueError(
            "Ledger invariant violated: wallet balances cannot be negative"
        )
    return entry


def write_audit(
    db: Session,
    *,
    action: str,
    entity_type: str,
    entity_id: str,
    actor_id: str | None = None,
    actor_role: str = "SYSTEM",
    reason: str | None = None,
) -> AuditLog:
    if actor_id is None and actor_role in {
        "SYSTEM",
        "ADMIN",
        "SUPPORT",
        "BILLER",
        "WORKER",
    }:
        actor_id = db.scalar(
            select(Account.id).where(Account.account_type == actor_role).limit(1)
        )
    row = AuditLog(
        actor_id=actor_id,
        actor_role=actor_role,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        reason=reason,
    )
    db.add(row)
    db.flush()
    return row


def _reject_ledger_mutation(mapper, connection, target):
    raise ValueError("Ledger entries are append-only and cannot be updated or deleted")


event.listen(LedgerEntry, "before_update", _reject_ledger_mutation)
event.listen(LedgerEntry, "before_delete", _reject_ledger_mutation)
event.listen(AuditLog, "before_update", _reject_ledger_mutation)
event.listen(AuditLog, "before_delete", _reject_ledger_mutation)
