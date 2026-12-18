from __future__ import annotations

from decimal import Decimal, InvalidOperation

from sqlalchemy.orm import Session

from app.models import SystemSetting
from app.services.ledger import write_audit

RUNTIME_SETTING_DEFAULTS: dict[str, tuple[str, str]] = {
    "basic_daily_limit_egp": ("5000.00", "Daily payment limit for BASIC customer wallets in EGP"),
    "verified_daily_limit_egp": ("30000.00", "Daily payment limit for VERIFIED customer wallets in EGP"),
    "agent_daily_limit_egp": ("30000.00", "Daily payment limit for AGENT wallets in EGP; confirm with the team"),
    "minimum_single_payment_egp": ("5.00", "Minimum bill amount for one payment in EGP"),
    "maximum_single_payment_egp": ("10000.00", "Maximum bill amount for one payment in EGP"),
    "velocity_max_payments": ("5", "Number of prior payments allowed in the rolling velocity window"),
    "velocity_window_seconds": ("60", "Velocity measurement window in seconds"),
    "velocity_block_minutes": ("10", "Temporary block duration after a velocity violation in minutes"),
}


def get_runtime_setting(db: Session, key: str) -> str:
    row = db.get(SystemSetting, key)
    if row:
        return row.value
    if key == "agent_daily_limit_egp":
        from app.config import settings

        return str(settings.agent_daily_limit_egp)
    try:
        return RUNTIME_SETTING_DEFAULTS[key][0]
    except KeyError as exc:
        raise ValueError(f"Unknown runtime setting: {key}") from exc


def get_runtime_decimal(db: Session, key: str) -> Decimal:
    return Decimal(get_runtime_setting(db, key))


def get_runtime_int(db: Session, key: str) -> int:
    return int(get_runtime_setting(db, key))


def list_runtime_settings(db: Session) -> list[dict]:
    output = []
    for key, (default, description) in RUNTIME_SETTING_DEFAULTS.items():
        row = db.get(SystemSetting, key)
        output.append(
            {
                "key": key,
                "value": row.value if row else get_runtime_setting(db, key),
                "default": default,
                "description": description,
            }
        )
    return output


def update_runtime_setting(db: Session, key: str, value: str, actor_id: str | None = None) -> SystemSetting:
    if key not in RUNTIME_SETTING_DEFAULTS:
        raise ValueError(f"Unsupported runtime setting: {key}")
    description = RUNTIME_SETTING_DEFAULTS[key][1]
    if key.endswith("_egp"):
        try:
            parsed = Decimal(value)
        except InvalidOperation as exc:
            raise ValueError("EGP setting must be a valid decimal number") from exc
        if not parsed.is_finite():
            raise ValueError("EGP setting must be a finite decimal number")
        if parsed < 0:
            raise ValueError("EGP setting cannot be negative")
        normalized = f"{parsed.quantize(Decimal('0.01')):.2f}"
    else:
        try:
            parsed_int = int(value)
        except ValueError as exc:
            raise ValueError("Velocity setting must be an integer") from exc
        if parsed_int <= 0:
            raise ValueError("Velocity setting must be greater than zero")
        normalized = str(parsed_int)

    candidate_min = Decimal(normalized) if key == "minimum_single_payment_egp" else get_runtime_decimal(db, "minimum_single_payment_egp")
    candidate_max = Decimal(normalized) if key == "maximum_single_payment_egp" else get_runtime_decimal(db, "maximum_single_payment_egp")
    if candidate_min >= candidate_max:
        raise ValueError("Minimum single payment must be less than maximum single payment")

    row = db.get(SystemSetting, key)
    if row is None:
        row = SystemSetting(key=key, value=normalized, description=description, updated_by=actor_id)
        db.add(row)
    else:
        row.value = normalized
        row.description = description
        row.updated_by = actor_id
    audit = write_audit(
        db,
        action="RUNTIME_SETTING_UPDATED",
        entity_type="SystemSetting",
        entity_id=key,
        actor_id=actor_id,
        actor_role="ADMIN",
        reason=f"{key}={normalized}",
    )
    row.updated_by = audit.actor_id
    db.commit()
    db.refresh(row)
    return row
