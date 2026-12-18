# ADR-003: Module Data Ownership in One Relational Database

- Status: Accepted
- Date: 2026-12-10
- Decision owners: PayLink team (confirm actual named owners before submission)

## Context
The project uses one PostgreSQL database but still requires bounded module responsibilities. Data ownership reduces accidental cross-module writes and makes later service extraction possible.

## Options

| Option | Benefits | Costs / risks |
|---|---|---|
| Shared tables freely read/write by all modules | Quick to build; fewer interfaces | Hidden coupling, hard-to-audit financial changes, painful extraction |
| One database with logical module ownership and public service interfaces | Retains relational transactions; clearer ownership; easier modular tests | Some read queries cross boundaries; requires code review discipline |
| Separate database per module | Strong isolation and autonomous deployment | Distributed transactions and more operations; excessive for this phase |

## Decision
Use one PostgreSQL database with logical ownership:

| Owner | Owned tables / records |
|---|---|
| Accounts & Wallet | `accounts`, `wallets`, `ledger_entries` |
| Biller Catalog & Fees | `billers`, `biller_services`, `fee_rules`, `promotions` |
| Runtime Configuration | `system_settings` (admin-managed operational limits) |
| Payment Processing | `billing_inquiries`, `payments`, `idempotency_records`, `payment_status_history`, `refund_requests` |
| Fees & Commissions | `commissions`, `revenue_entries` |
| Notifications | `notifications`, notification delivery outcome records |
| Reconciliation | `settlement_batches`, `settlement_records`, `reconciliation_reports`, `reconciliation_items` |
| Cross-cutting | `audit_logs`, `outbox_events`, `processed_callbacks`, `processed_events` |

## Consequences
- One relational transaction can atomically place a hold and create its idempotency/payment records.
- ORM models are currently centralized in `app/models.py` for delivery simplicity; ownership is logical and enforced by service interfaces/code review, not by separate database schemas.
- If a module is extracted later, the table ownership map helps define data migration and API contracts.
