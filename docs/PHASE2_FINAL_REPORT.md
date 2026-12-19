# PayLink - Phase 2 Final System Report

**Project:** PayLink Year Work Project  
**Phase:** 2 - Final System  
**Implementation date:** 10 December 2026  
**Stack:** Python 3.12, FastAPI, PostgreSQL, SQLAlchemy, Alembic, RabbitMQ, Docker Compose  
**Baseline:** Phase 1 Requirements & Design Pack

## Team

| Student ID | Student name |
|---|---|
| 20240522 | Mohamed Fouad Abdelmoneim |
| 20240520 | Mohamed Farag Fawzi |
| 20240257 | Seif Ahmed Abdelaziz |
| 20242315 | Mahmoud Seif-Eldin |

> Confirm the final team list and add actual Phase 2 role ownership before course upload. No roles have been inferred in this report.

## 1. Executive Summary

PayLink is a wallet-backed bill-payment backend for customers and retail agents. Phase 2 turns the Phase 1 requirements and diagrams into a runnable FastAPI application with relational persistence, three mock biller integrations, wallet ledger accounting, payment-state enforcement, asynchronous notifications and reconciliation, automated tests, Docker Compose deployment files, and GitHub Actions workflows.

The application currently exposes **41 REST operations** in OpenAPI and defines **24 relational tables**. The latest local automated test run (17 December 2026, Python 3.13) completed with **48 tests passing** and **86% statement coverage** across the domain and service packages. A separate Alembic migration/seed smoke test against SQLite created all 24 business tables, seeded three billers, and seeded eight runtime settings. The tests cover all eight mandatory Student Brief hard cases, plus payment refund, retry exhaustion, idempotency payload mismatch, admin-editable runtime limits and validation, service disablement, agent commission, fee calculation, state transitions, and OpenAPI operation count.

The core API is a **Layered Modular Monolith**. Biller integrations use adapter/factory boundaries. Notifications and Reconciliation run as separate RabbitMQ consumers using a transactional outbox. The database uses Decimal/Numeric values for money, append-only ledger/audit records, and wallet-row locking for payment holds.

This package includes code, migrations, Docker/Compose definitions, CI/deployment workflows, ADRs, a pattern catalogue, a deployment comparison, the ElectroCo v2 change description, a demo script, a prompt log, and this report.

**Verification boundary:** local Python tests were run. Docker Compose, PostgreSQL-specific locking, RabbitMQ end-to-end behavior, GitHub Actions, deployment on a self-hosted runner, and the 100-payments/second load target have not been executed in this environment. Those are explicitly listed as handover checks rather than claimed as passing evidence.

## 2. Scope Delivered

| Student Brief requirement | Phase 2 implementation |
|---|---|
| Accounts and Wallet | Registration, basic/verified level, customer/agent account, wallet, top-up, ledger and balances derived from ledger entries |
| Biller Catalog | Active billers, services, required fields, min/max bounds, fee rules and promotions |
| Payment Processing | Inquiry, payment orchestration, idempotency, payment history, wallet hold/capture/release, refunds |
| Biller Integration | ElectroCo v2 REST/JSON, AquaCo SOAP-style XML, TopUpNet asynchronous callback |
| Fees and Commissions | Fixed, percentage/minimum, tiered, promotion override, agent commission |
| Fraud Checks | Account block, single-payment bounds, database-backed daily limits, rolling velocity rule |
| Runtime Configuration | Admin-editable daily/single-payment and velocity limits without redeployment; audit log |
| Notifications | SMS/PUSH notification records and retry logic in a worker process |
| Reconciliation | Settlement CSV upload, asynchronous processing, discrepancy report and review items |
| API documentation | FastAPI-generated OpenAPI and Swagger UI at `/docs` |
| Database | 24 business tables and an Alembic migration |
| Design patterns | Adapter, Factory, Strategy, State, Chain of Responsibility; Outbox/Observer-style event handling also used |
| Architecture evolution | RabbitMQ publisher and separate Notifications/Reconciliation workers |
| ElectroCo change request | v2 field names, piasters, HMAC request signature isolated in integration adapter/configuration |
| DevOps | Dockerfiles, Compose stack, GitHub Actions CI and self-hosted local deployment workflow |
| User interface | Web front end in `frontend/` (customer wallet/pay/history/notifications and an admin console covering every OpenAPI operation), served by nginx on port 3000 with an `/api` proxy |

## 3. Architecture

### 3.1 Selected architecture

The core application is a **Layered Modular Monolith** with hexagonal-style adapters at external boundaries. It runs as one FastAPI API deployment with one PostgreSQL database. Domain modules retain clear responsibilities and public service boundaries.

`Clients -> FastAPI API Layer -> Application Services -> Domain Rules / PostgreSQL / Biller Adapters / Transactional Outbox -> RabbitMQ -> Notifications and Reconciliation Workers.`

### 3.2 Module responsibilities

- Accounts & Wallet owns account/wallet/ledger data and ledger-derived balances.
- Biller Catalog owns biller/service availability, required fields and amount bounds.
- Payment Processing owns payment state, idempotency and orchestration.
- Biller Integration translates external protocols into normalized results.
- Fees & Commissions owns fee strategies and agent commission calculations.
- Fraud Checks evaluates the account and transaction before the hold is created.
- Notifications stores delivery outcomes and retries through a worker.
- Reconciliation stores settlement batches, settlement rows, reports and discrepancies.
- Audit is cross-cutting and records financial mutations and privileged operations.

### 3.3 Event-driven evolution

Payment status changes and settlement upload events are written to `outbox_events` in the same database transaction as the business change. An outbox publisher sends durable messages to RabbitMQ after commit. Separate consumers process Notifications and Reconciliation. Consumers record processed event IDs to suppress duplicate redeliveries. RabbitMQ is treated as an at-least-once delivery system; the application does not claim exactly-once transport.

Three Architecture Decision Records are included:

- `docs/adr/ADR-001-architecture-style.md`
- `docs/adr/ADR-002-module-communication.md`
- `docs/adr/ADR-003-data-ownership.md`

A performance/availability/modifiability analysis is in `docs/architecture/quality-attributes.md`.

## 4. Data Model and Financial Integrity

The schema contains 24 business tables: `accounts`, `wallets`, `billers`, `biller_services`, `fee_rules`, `system_settings`, `promotions`, `billing_inquiries`, `payments`, `idempotency_records`, `ledger_entries`, `payment_status_history`, `refund_requests`, `commissions`, `notifications`, `audit_logs`, `outbox_events`, `processed_callbacks`, `settlement_batches`, `settlement_records`, `reconciliation_reports`, `reconciliation_items`, `revenue_entries`, and `processed_events`. The separate `alembic_version` table tracks the applied migration.

Money uses Python `Decimal` and PostgreSQL `NUMERIC(14,2)`. ElectroCo v2 amounts convert between EGP and piasters at the integration boundary. Wallet available/held balances are sums of append-only ledger deltas; they are not maintained as direct mutable balance fields. On PostgreSQL, wallet operations use `SELECT ... FOR UPDATE` to serialize holds. The initial migration also installs PostgreSQL triggers that reject `UPDATE`/`DELETE` on ledger and audit tables; ORM-level guards apply in local tests as well.

## 5. Payment Lifecycle and Business Rules

The Payment State Machine only permits the Student Brief transitions:

- `Initiated -> FundsHeld` when fraud checks pass and the wallet has sufficient funds.
- `Initiated -> Rejected` when checks fail or funds are insufficient.
- `FundsHeld -> SentToBiller` when dispatched.
- `SentToBiller -> Completed` or `Failed` based on confirmed biller outcome.
- `SentToBiller -> Unknown` when the live timeout occurs.
- `Unknown -> Completed` or `Failed` when a later callback/retry/settlement establishes the result.
- `Failed -> Refunded` after the held funds are released.

`Completed`, `Rejected`, and `Refunded` are final. A post-completion refund is a separate `RefundRequest` with support approval and a compensating ledger credit; it does not change `Payment.status` from `Completed`.

Other retained Phase 1 decisions include:

- Same payer/idempotency key and same request hash returns the original payment; a changed payload returns HTTP 409.
- Basic customer daily limit is EGP 5,000; verified customer limit is EGP 30,000.
- Daily usage counts bill amount plus fee for FundsHeld/SentToBiller/Unknown/Completed and releases quota for Failed/Refunded.
- Single bill amount is between EGP 5 and EGP 10,000.
- Electricity/water fee is EGP 2.50 fixed; mobile top-up is 1.5% with EGP 1 minimum; a tiered strategy is also implemented.
- Promotion can override the chosen biller fee to zero.
- Agent commission is 40% of actual service fee and is credited only on Completed. A 0-fee promotion yields zero commission.
- Live timeout is 10 seconds. Unknown payments keep funds held and are retried after 1, 5, and 15 minutes before waiting for reconciliation.
- Timestamps are stored in UTC; daily windows use Africa/Cairo.

The numeric agent-wallet daily limit is not defined by the Student Brief. It is initialized through `AGENT_DAILY_LIMIT_EGP` and can be changed at runtime through the admin settings API; the team must confirm the intended value.

## 6. Biller Integrations and ElectroCo v2

Three mock billers run in the Compose stack:

1. **ElectroCo:** REST/JSON v2; inquiry/payment fields use the v2 names, amounts are sent in piasters, and requests are signed with HMAC-SHA256 in `X-Request-Signature`.
2. **AquaCo:** SOAP-style XML over HTTP; adapter builds XML requests and normalizes XML responses.
3. **TopUpNet:** asynchronous REST; initial response is accepted, then a callback reports success/failure. Callback IDs are stored to suppress duplicates.

The new ElectroCo v2 contract is isolated in `app/integrations/electroco_v2.py` and the mock contract in `mocks/main.py`; shared configuration and currency conversion are in `app/config.py`, `compose.yaml`, `.env.example`, and `app/domain/money.py`. Payment Processing only consumes the common adapter result interface. Because the original Phase 1 source was an empty application skeleton, the v2 report is an integration-isolation demonstration rather than a verified Git diff from a pre-existing ElectroCo v1 implementation. The team should attach the actual repository diff from its Phase 1 tag.

Full details: `docs/electroco-v2-change.md`.

## 7. Design Patterns

Five primary patterns are implemented:

| Pattern | Problem addressed | Implementation |
|---|---|---|
| Adapter | Hide provider protocol differences | `app/integrations/` |
| Factory | Select adapter by biller configuration | `app/integrations/factory.py` |
| Strategy | Support multiple fee policies | `app/domain/fees.py` |
| State | Prevent illegal payment transitions | `app/domain/payment_state.py` |
| Chain of Responsibility | Compose fraud rules | `app/domain/fraud.py` |

An additional transactional outbox and Observer-style event-consumer structure decouples Notifications and Reconciliation. The full catalogue contains representative before/after examples, prompts, critiques and final folders in `docs/patterns/design-patterns.md`.

## 8. Tests and Hard Cases

The command below was run locally on 17 December 2026 (an earlier run on 10 December gave 23 tests / 84.06%):

```bash
pytest -q --cov=app.domain --cov=app.services --cov-report=term --cov-fail-under=70
```

**Result: 48 passed; 86% statement coverage** (707 statements) across `app.domain` and `app.services`. The run used Python 3.13; Python 3.12 is the target runtime in the Dockerfiles. Alembic + seed also passed a separate SQLite smoke check (24 business tables, 3 billers, 8 runtime settings).

| # | Mandatory hard case | Automated test outcome |
|---:|---|---|
| 1 | Duplicate request / retry | Same key returns same payment; one hold/ledger debit |
| 2 | ElectroCo 12-second response | 10-second timeout becomes Unknown; hold remains |
| 3 | AquaCo refusal | Failed then Refunded; hold release recorded |
| 4 | Simultaneous payments exceed available funds | One completed, one rejected; no negative balance |
| 5 | SMS provider unavailable | Payment remains completed; four delivery attempts; Undelivered |
| 6 | Duplicate TopUpNet success callback | One completion; duplicate ignored and audit logged |
| 7 | Settlement contradicts local Failed state | Discrepancy open for review; payment not silently rewritten |
| 8 | New biller onboarding | New adapter registry key and catalog entry; payment orchestration unchanged |

Additional tests cover completed payment refunds, retry exhaustion without auto-refund, changed-payload idempotency conflict, admin-editable daily limits and validation, service disablement, agent 40% commission, and OpenAPI operation count. The inspected OpenAPI schema currently contains 41 REST operations.

### TDD evidence caveat

The automated tests exist and pass, but authentic **test-first commit history** cannot be inferred from the final files. The team must retain real red -> green -> refactor commit sequences for at least three features in the shared Git repository and add the commit hashes/PR links to the report. No commit history is fabricated in this package.

Detailed command and mapping: `docs/test-evidence.md`.

## 9. Deployment and CI/CD

`compose.yaml` defines PostgreSQL, RabbitMQ, the mock biller server, the API, an outbox publisher, Notifications worker, Reconciliation worker and retry worker. Dockerfiles are provided for API, worker and mock biller images. The API startup runs Alembic migration and seed before Uvicorn.

`/.github/workflows/ci.yml` is configured to run on pushes and pull requests. It provisions PostgreSQL and RabbitMQ services, installs dependencies, runs Ruff lint, pytest with a 70% coverage threshold, and builds the four images (API, worker, mock billers, front end). Ruff uses a pinned rule set in `ruff.toml` so a newer Ruff release cannot turn the pipeline red.

`/.github/workflows/deploy.yml` runs on `main` and targets a self-hosted Linux Docker runner. The deployment script builds commit-tagged images, restarts the stack, polls `/ready` (API) and the front end through nginx, and attempts rollback to the previous image tag if readiness fails. `docs/operations/deployment-runbook.md` explains runner setup, secrets, deploy and rollback.

**External verification still required:** Docker was not available in the build environment, and the project was not connected to the team's GitHub repository. Therefore Compose startup, image builds, GitHub CI, self-hosted deployment and rollback have not been run here. The team must retain actual green-run evidence.

## 10. Performance, Availability and Modifiability

The Student Brief target is 100 payments/second for 60 seconds. A k6 script is included at `scripts/load-test.js`; it expects at least 100 verified, funded account IDs to be prepared in the test environment. The load target has not been measured yet. Do not use the code coverage result as performance evidence.

Availability improves because notifications/reconciliation work is queued independently; the outbox protects events committed to PostgreSQL; and workers can restart/retry. PostgreSQL and RabbitMQ remain shared dependencies and require backup, monitoring, dead-letter queue and recovery planning before production. Modifiability benefits from the adapter boundary and fee/state/fraud rule separation.

## 11. Deployment Options

The project provides a reproducible local Docker Compose stack for grading and demo. A virtual machine offers a relatively simple always-on deployment but places OS patching, firewalling, backup, monitoring and availability on the team. A managed container service offers easier orchestration and scaling, but adds platform/IAM/network complexity and may cost more. The qualitative cost/scaling/risk matrix is in `docs/deployment-comparison.md`. No cloud service has been provisioned and no current provider price has been represented as a quote.

## 12. AI Use and Lessons

The Phase 2 prompt log includes sixteen entries documenting design prompts and corrections. Important corrections include using an outbox instead of direct broker calls, treating RabbitMQ as at-least-once, aligning retry attempts with “initial plus three retries”, preserving Completed as a terminal state, using per-request test clients for the concurrency test, and keeping ElectroCo v2 field/piaster/signature logic inside its adapter.

See `docs/phase2-prompt-log.md`. Team members should update author names, PR links and commit references based on the actual shared repository.

## 13. Remaining Team Actions

1. Run the Docker Compose stack on a Docker-enabled team machine and verify every container is healthy.
2. Push code to the team repository, obtain review, and retain a green CI link.
3. Configure the self-hosted runner and demonstrate deployment/health check/rollback on `main`.
4. Create/retain three genuine test-first Git commit sequences and add their hashes.
5. Execute the k6 load test and record throughput, error rate and p95.
6. Record the 8-minute demo using the real team deployment.
7. Confirm the numeric agent-wallet daily limit and commission reversal behavior if an agent-assisted completed payment is later refunded.

This report and the accompanying code constitute the Phase 2 implementation package; the items above are environment/team evidence that must be completed before claiming that every external course acceptance criterion has been verified.


## 14. Final review against the Phase 1 acceptance criteria (17 December 2026)

Before submission the finished system was re-checked story by story against `docs/requirements.md`. Acceptance tests were written first from the Phase 1 scenarios (`tests/test_phase1_acceptance.py`); the ones that failed exposed real gaps, which were then fixed:

| Story | Gap found | Fix |
|---|---|---|
| US-01 | Invalid registration returned HTTP 422 | Validation errors now return HTTP 400 with field-level `errors` |
| US-02 | Re-upgrading a verified account gave no "already verified" signal | Non-destructive response with `already_verified: true` |
| US-04 | Top-up on a blocked account returned 400 | `AccountBlockedError` -> HTTP 403 |
| US-08 | A failed inquiry leaked the raw HTTP-client text and internal biller URL | `app/services/biller_errors.py` returns a clear biller-named message (422 / 502 / 503) and creates no payment or hold |
| US-14 | The TopUpNet callback was unauthenticated, so anyone knowing a payment reference could mark it paid | Shared secret in `X-Callback-Secret` (`TOPUPNET_CALLBACK_SECRET`), constant-time comparison, HTTP 401 otherwise |
| Brief 2.4 | The AquaCo mock answered instantly and could not parse its own requests (`body: str` was read as a query parameter) and returned XML as JSON | Mock reads the raw XML body, returns `text/xml`, and waits 2-4 s |
| CI | `ruff check .` failed with 109 findings under current Ruff defaults, which would have made the pipeline red | `ruff.toml` pins the rule set |

A web front end (`frontend/`) was added and every OpenAPI operation has a screen. It was driven end to end in a headless browser (registration, top-up, ElectroCo and AquaCo payments, a refused payment returning funds, refund request and approval, account block/unblock, biller/service/fee administration, reconciliation upload, callback simulator).
