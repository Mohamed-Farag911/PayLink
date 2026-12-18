from __future__ import annotations


from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.money import money
from app.models import (
    Payment,
    ReconciliationItem,
    ReconciliationReport,
    SettlementBatch,
    SettlementRecord,
)
from app.services.ledger import write_audit


def process_settlement_batch(db: Session, batch_id: str) -> ReconciliationReport:
    batch = db.get(SettlementBatch, batch_id)
    if not batch:
        raise ValueError("Settlement batch not found")
    existing = db.scalar(select(ReconciliationReport).where(ReconciliationReport.batch_id == batch_id))
    if existing:
        return existing
    settlement_rows = db.scalars(select(SettlementRecord).where(SettlementRecord.batch_id == batch_id)).all()
    report = ReconciliationReport(batch_id=batch_id, total_records=len(settlement_rows), matched_records=0, discrepancy_count=0)
    db.add(report)
    db.flush()
    for row in settlement_rows:
        payment = db.scalar(select(Payment).where(Payment.payment_reference == row.payment_reference))
        discrepancy = None
        if not payment:
            discrepancy = "PAYMENT_NOT_FOUND"
        elif payment.biller_code != batch.biller_code:
            discrepancy = "BILLER_CODE_MISMATCH"
        elif money(payment.bill_amount) != money(row.amount):
            discrepancy = "AMOUNT_MISMATCH"
        elif payment.status != row.biller_status:
            discrepancy = "STATUS_MISMATCH"
        if discrepancy:
            report.discrepancy_count += 1
            db.add(
                ReconciliationItem(
                    report_id=report.id,
                    payment_id=payment.id if payment else None,
                    payment_reference=row.payment_reference,
                    local_status=payment.status if payment else None,
                    biller_status=row.biller_status,
                    local_amount=payment.bill_amount if payment else None,
                    biller_amount=money(row.amount),
                    discrepancy_type=discrepancy,
                    review_status="OPEN",
                )
            )
        else:
            report.matched_records += 1
    batch.status = "RECONCILED"
    write_audit(db, action="RECONCILIATION_COMPLETED", entity_type="ReconciliationReport", entity_id=report.id, reason=f"{report.discrepancy_count} discrepancies flagged")
    db.commit()
    db.refresh(report)
    return report
