# PayLink Phase 2 - Architecture Overview

## Chosen style

**Layered Modular Monolith** for the core API, with **hexagonal-style adapters** around external billers and a broker-based worker split for Notifications and Reconciliation.

The customer-facing API remains one deployable FastAPI application and one relational database. Inside the application, modules expose service-level public interfaces. External systems are behind ports/adapters. Notifications and Reconciliation were evolved into separate worker processes consuming RabbitMQ events, rather than split into independently owned microservice databases.

## Logical view

```mermaid
flowchart TB
  Client[Mobile app / Agent terminal / Admin] --> Web[Web front end - nginx :3000]
  Web -->|/api proxy| API[FastAPI API layer]
  Client --> API
  API --> APP[Application services]
  APP --> DOM[Domain rules]
  APP --> DB[(PostgreSQL)]
  APP --> OUTBOX[Transactional outbox]
  APP --> BI[Biller adapter port]
  BI --> EC[ElectroCo v2 adapter]
  BI --> AQ[AquaCo SOAP adapter]
  BI --> TN[TopUpNet async adapter]
  EC --> MOCK[Mock biller server]
  AQ --> MOCK
  TN --> MOCK
  OUTBOX --> PUB[Outbox publisher]
  PUB --> MQ[(RabbitMQ)]
  MQ --> NW[Notifications worker]
  MQ --> RW[Reconciliation worker]
  NW --> NP[Notification provider port]
  RW --> DB
  RETRY[Unknown-payment retry worker] --> DB
  RETRY --> BI
```

## Layers

| Layer | What belongs here | Examples |
|---|---|---|
| API / Presentation | HTTP routes, validation, transport errors, OpenAPI | `app/main.py`, `app/schemas.py` |
| Application | Use-case orchestration and transaction boundaries | `app/services/payments.py`, `catalog.py`, `refunds.py` |
| Domain | Payment states, money, fee strategies, fraud chain | `app/domain/` |
| Infrastructure | SQLAlchemy persistence, RabbitMQ, external HTTP/XML adapters | `app/database.py`, `app/workers/`, `app/integrations/` |

## Module boundaries

- **Accounts & Wallet** owns Account, Wallet, LedgerEntry, and balance calculations.
- **Biller Catalog** owns Biller, BillerService, FeeRule, and Promotion configuration.
- **Runtime Configuration** owns admin-editable `SystemSetting` values for daily/single-payment/velocity limits and records updates in AuditLog.
- **Payment Processing** owns Payment, IdempotencyRecord, PaymentStatusHistory, and orchestration.
- **Biller Integration** owns protocol-specific communication and conversion from provider responses to normalized results.
- **Fees & Commissions** owns fee calculation strategies and commission calculation rules.
- **Fraud Checks** evaluates account status, single-payment bounds, daily limit, and velocity rules before funds are held.
- **Notifications** owns NotificationRecord and delivery attempts.
- **Reconciliation** owns settlement batches, settlement records, reports, and discrepancy items.
- **Audit** is cross-cutting; financial mutations and privileged administrative operations append audit records.

## Request flow: pay a bill

1. The API validates the request and identifies the payer and inquiry.
2. Payment service checks idempotency (payer + key + request hash).
3. It starts a DB transaction, locks the wallet row (`SELECT ... FOR UPDATE` on PostgreSQL), evaluates fraud rules, and checks available funds.
4. It writes the hold ledger entry and moves the payment through `Initiated -> FundsHeld -> SentToBiller`.
5. The transaction commits before the provider call.
6. The selected adapter performs the external call. Success captures the held amount; refusal moves `Failed -> Refunded` and appends a hold-release entry; timeout moves to `Unknown` and preserves the hold.
7. Status-change events are written to the outbox in the same DB transaction. The publisher forwards them to RabbitMQ; workers process notifications or reconciliation separately.

## Event delivery

The outbox is used to avoid the dual-write failure where the database commits but broker publishing fails (or vice versa). The publisher sends durable messages. Consumers store a processed-event key so a broker redelivery does not repeat side effects. RabbitMQ delivery is treated as at-least-once; the application provides idempotent handling rather than assuming exactly-once transport.

## Persistence

The database is relational and has more than ten domain tables. Alembic owns schema migration. SQLAlchemy `Numeric(14,2)` is used for EGP amounts; Python `Decimal` performs arithmetic. Wallet balances are derived from ledger deltas, not overwritten as stored balance columns.

## Deployment units

- `api`: FastAPI app and migration/seed startup.
- `db`: PostgreSQL.
- `mock-billers`: mock ElectroCo v2, AquaCo, and TopUpNet API contracts.
- `rabbitmq`: durable event queues.
- `outbox-publisher`: publishes committed outbox events.
- `notifications-worker`: delivers SMS/PUSH through a provider port.
- `reconciliation-worker`: processes settlement batches.
- `retry-worker`: re-queries unknown live payments on the configured schedule.

## Quality trade-offs

The modular monolith keeps local development, transactions, and deployments simple while preserving internal boundaries. A single API/database may become a scaling bottleneck; workers can scale independently because Notifications and Reconciliation are isolated. The transactional outbox and idempotent consumers improve recovery, but RabbitMQ and worker operations add deployment complexity. See `quality-attributes.md` and ADRs.
