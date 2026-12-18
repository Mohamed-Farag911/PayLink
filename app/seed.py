from decimal import Decimal

from sqlalchemy import select

from app.database import Base, SessionLocal, engine
from app.models import Account, Biller, BillerService, FeeRule, SystemSetting, Wallet
from app.services.runtime_config import RUNTIME_SETTING_DEFAULTS


def seed_database() -> None:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        if not db.scalar(select(Biller).limit(1)):
            definitions = [
                ("ELECTROCO", "ElectroCo", "REST_JSON_V2", "electroco_v2", "ELECTRICITY", "Electricity", {"meter_ref": "string"}, "FIXED"),
                ("AQUACO", "AquaCo", "SOAP_XML", "aquaco_soap", "WATER", "Water", {"water_account": "string"}, "FIXED"),
                ("TOPUPNET", "TopUpNet", "REST_ASYNC", "topupnet_async", "MOBILE_TOPUP", "Mobile Top-up", {"phone_number": "string", "amount": "decimal"}, "PERCENTAGE"),
            ]
            for code, name, protocol, adapter, service_code, service_name, fields, fee_type in definitions:
                biller = Biller(code=code, name=name, protocol=protocol, adapter_key=adapter, active=True)
                db.add(biller)
                db.flush()
                service = BillerService(
                    biller_id=biller.id,
                    code=service_code,
                    name=service_name,
                    category=service_code,
                    required_fields=fields,
                    min_amount=Decimal("5.00"),
                    max_amount=Decimal("10000.00"),
                    active=True,
                )
                db.add(service)
                db.flush()
                if fee_type == "FIXED":
                    rule = FeeRule(service_id=service.id, fee_type="FIXED", fixed_amount=Decimal("2.50"))
                else:
                    rule = FeeRule(service_id=service.id, fee_type="PERCENTAGE", percentage=Decimal("1.5"), minimum_fee=Decimal("1.00"))
                db.add(rule)
        admin = db.scalar(select(Account).where(Account.account_type == "ADMIN").limit(1))
        if not admin:
            admin = Account(
                account_type="ADMIN",
                full_name="PayLink Local Admin",
                phone_number="+200000000001",
                email="admin@paylink.local",
                verification_level="VERIFIED",
                status="ACTIVE",
            )
            db.add(admin)
            db.flush()
            db.add(Wallet(account_id=admin.id, currency="EGP"))
            support = Account(
                account_type="SUPPORT",
                full_name="PayLink Local Support",
                phone_number="+200000000002",
                email="support@paylink.local",
                verification_level="VERIFIED",
                status="ACTIVE",
            )
            system = Account(
                account_type="SYSTEM",
                full_name="PayLink System Actor",
                phone_number="+200000000003",
                email="system@paylink.local",
                verification_level="VERIFIED",
                status="ACTIVE",
            )
            db.add_all([support, system])
            db.flush()
            db.add_all([Wallet(account_id=support.id, currency="EGP"), Wallet(account_id=system.id, currency="EGP")])
        for key, (default_value, description) in RUNTIME_SETTING_DEFAULTS.items():
            if db.get(SystemSetting, key) is None:
                value = default_value
                if key == "agent_daily_limit_egp":
                    from app.config import settings

                    value = str(settings.agent_daily_limit_egp)
                db.add(SystemSetting(key=key, value=value, description=description))
        db.commit()


if __name__ == "__main__":
    seed_database()
