# ADR-001: Layered Modular Monolith for the PayLink Core

- Status: Accepted
- Date: 2026-12-10
- Decision owners: PayLink team (confirm actual named owners before submission)

## Context
PayLink needs consistent wallet/ledger transactions, an extensible biller catalog, at least three heterogeneous biller integrations, and a team-friendly local deployment. Phase 1 selected Python FastAPI and PostgreSQL. The Student Brief explicitly requires a layered or hexagonal modular monolith first, then event-driven/service-based evolution for Notifications and Reconciliation in Phase 2.

## Options

| Option | Benefits | Costs / risks |
|---|---|---|
| Layered modular monolith | Simple deploy; atomic database transactions; clear layers and module packages; fast local development | A single API deployment can become a scaling bottleneck; boundaries can erode without review |
| Hexagonal modular monolith | Strong isolation of external systems; adapters make biller changes local; domain code testable without HTTP/DB | More interfaces and indirection; team must maintain clear ports/adapters |
| Microservices from the start | Independent service scaling and deployment | More infrastructure, distributed transactions, network failure modes, and operational burden than this project needs |

## Decision
Use a **Layered Modular Monolith** for the core API with **hexagonal-style ports/adapters** for billers and notifications. Keep Accounts, Wallet, Catalog, Payments, Fees, and Fraud inside the core application boundary. Run Notifications and Reconciliation in separate worker processes connected by RabbitMQ and the transactional outbox.

## Consequences
- Payment + ledger + idempotency changes share one PostgreSQL transaction where needed.
- Biller protocol differences do not leak into payment orchestration.
- Notifications and Reconciliation can scale/restart independently.
- The team must preserve module ownership and avoid importing another module's ORM details directly.
- This is not a claim that the whole project is microservices; the core remains a modular monolith.
