"""Initial PayLink Phase 2 schema.

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-10
"""

from alembic import op

from app import models  # noqa: F401
from app.database import Base

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    if bind.dialect.name == "postgresql":
        op.execute("""
        CREATE OR REPLACE FUNCTION paylink_reject_immutable_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'table % is append-only; UPDATE and DELETE are forbidden',
                TG_TABLE_NAME;
        END;
        $$ LANGUAGE plpgsql;
        """)
        for table_name in ("ledger_entries", "audit_logs"):
            op.execute(f"""
            CREATE TRIGGER {table_name}_append_only
            BEFORE UPDATE OR DELETE ON {table_name}
            FOR EACH ROW EXECUTE FUNCTION paylink_reject_immutable_mutation();
            """)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for table_name in ("ledger_entries", "audit_logs"):
            op.execute(
                f"DROP TRIGGER IF EXISTS {table_name}_append_only ON {table_name}"
            )
        op.execute("DROP FUNCTION IF EXISTS paylink_reject_immutable_mutation()")
    Base.metadata.drop_all(bind=bind)
