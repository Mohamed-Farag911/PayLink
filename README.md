# PayLink - Phase 2 Final System

A bill-payment and digital-wallet backend built with **Python 3.12, FastAPI, PostgreSQL, SQLAlchemy, Alembic, and RabbitMQ**. It implements the team decisions captured in the Phase 1 requirements pack and the Phase 2 scope in the Student Brief.

> Local educational project. The included notification provider, billers, and API keys are mocks/development defaults. Replace them and add real authentication, secrets management, monitoring, and operational controls before any real-money use.

## Run with Docker (two commands)

PowerShell:

```powershell
Copy-Item .env.example .env
```

```powershell
docker compose up --build -d
```

Bash:

```bash
cp .env.example .env
```

```bash
docker compose up --build -d
```

The API container runs the Alembic migration and seeds the demo catalog before starting FastAPI.

- API: <http://localhost:8000>
- Swagger / OpenAPI: <http://localhost:8000/docs>
- OpenAPI JSON: <http://localhost:8000/openapi.json>
- Readiness: <http://localhost:8000/ready>
- Liveness: <http://localhost:8000/health>
- Mock billers: <http://localhost:8101/health>
- RabbitMQ management UI: <http://localhost:15672> (`paylink` / value of `RABBITMQ_PASSWORD` in `.env`)

Check containers and logs:

```bash
docker compose ps
docker compose logs -f api notifications-worker reconciliation-worker retry-worker outbox-publisher
```

Stop without deleting PostgreSQL data:

```bash
docker compose down
```

Delete the local database volume too (destructive):

```bash
docker compose down -v
```

## Web front end

A no-build web app lives in `frontend/` (plain HTML/CSS/JS). `docker compose up --build -d` now also starts it:

- **App: <http://localhost:3000>** — customer wallet, top-up, pay-a-bill (inquiry -> confirm -> live status), history with refund requests, notifications.
- **Admin: <http://localhost:3000/#/admin>** — unlock with `ADMIN_API_KEY`; overview, accounts (find, verify, block/unblock), billers/services/fee rules/promotions (create and edit), limits, refund approvals, settlement upload and reports, audit log, and a System tab (health checks, Swagger link, inquiry lookup, TopUpNet callback simulator).
- nginx serves the files and proxies `/api/*` to the API container, so the browser needs no CORS setup.

Without Docker (API already running on port 8000): `cd frontend && python3 serve.py 3000 http://localhost:8000`.
To host the front end elsewhere (Vite/React/etc.), set `API_BASE` in `frontend/config.js` to `http://localhost:8000/api/v1` and add its origin to `CORS_ORIGINS` in `.env`.

Every operation in Swagger (`/docs`, also reachable at <http://localhost:3000/docs>) is used by the UI. Added to the API for the UI: `GET /api/v1/accounts/lookup/by-phone` (demo sign-in; the API has no passwords/tokens), `GET /api/v1/admin/refunds` and `GET /api/v1/admin/billers` (admin lists incl. inactive billers).
Demo values to try with the mock billers: meter/water account `METER123` succeeds; a reference starting with `FAIL` is refused (funds returned); starting with `SLOW` times out (payment stays UNKNOWN).

## Local Python test run (without Docker)

Python 3.12 is the target runtime. SQLite is used only as the local test fallback; production Compose is configured for PostgreSQL.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements-dev.txt
pytest -q --cov=app.domain --cov=app.services --cov-report=term-missing
```

Lint:

```bash
ruff check .
```

## Demo flow

1. Register a customer using `POST /api/v1/accounts`.
2. Top up the wallet using `POST /api/v1/wallets/{account_id}/topups`.
3. List active billers using `GET /api/v1/billers`.
4. Create an inquiry using `POST /api/v1/inquiries`.
5. Create a payment using `POST /api/v1/payments` with an `Idempotency-Key`-equivalent body value (`idempotency_key`).
6. Inspect the payment and state history using `GET /api/v1/payments/{payment_id}`.
7. Observe SMS/PUSH processing in `GET /api/v1/notifications/{account_id}` after the notification worker consumes the outbox event.
8. Upload a settlement CSV using `POST /api/v1/admin/reconciliation/upload` and inspect the generated report.

An importable Postman-style request collection is supplied at `docs/PayLink-Phase2-API.postman_collection.json`.

## Demo credentials / headers

The project seeds demonstration ADMIN, SUPPORT, and SYSTEM actor records. Administrative/support endpoints use this development header:

```http
X-Admin-Key: local-admin-key-change-me
```

Change `ADMIN_API_KEY`, `POSTGRES_PASSWORD`, and `ELECTROCO_API_KEY` in `.env` before sharing the Compose stack. These defaults are not production credentials.

## Main modules

| Module | Responsibility | Main code |
|---|---|---|
| Accounts & Wallet | Account registration, wallets, top-ups, ledger, balances | `app/models.py`, `app/services/ledger.py`, `app/main.py` |
| Biller Catalog | Billers, services, required fields, min/max values | `app/services/catalog.py` |
| Payment Processing | Payment orchestration, state transitions, holds, idempotency | `app/services/payments.py`, `app/domain/payment_state.py` |
| Biller Integration | Protocol-specific adapters and adapter factory | `app/integrations/` |
| Fees & Commissions | Fixed, percentage, tiered and promotional fees; agent commission | `app/domain/fees.py`, `app/services/payments.py` |
| Fraud Checks | Blocked account, daily limit, amount and velocity rules | `app/domain/fraud.py` |
| Notifications | Outbox events, RabbitMQ consumer, retry and delivery status | `app/services/outbox.py`, `app/workers/handlers.py` |
| Reconciliation | Settlement CSV intake, matching, discrepancy report | `app/services/reconciliation.py`, `app/workers/handlers.py` |

## Architecture and design patterns

PayLink is a **Layered Modular Monolith**. Notifications and Reconciliation are separately deployed worker processes connected through RabbitMQ and a transactional outbox, as required for the Phase 2 event-driven evolution. See:

- `docs/architecture/architecture-overview.md`
- `docs/adr/ADR-001-architecture-style.md`
- `docs/adr/ADR-002-module-communication.md`
- `docs/adr/ADR-003-data-ownership.md`
- `docs/patterns/design-patterns.md`

## API coverage

FastAPI publishes the live API schema at `/openapi.json`. The current implementation exposes **41 REST operations**. Route groups include accounts/wallet, catalog, inquiries, payments, refunds, admin configuration, notifications, audit, settlement upload, and reconciliation reports.

## Tests and current verification

The local test suite covers the eight Student Brief hard cases plus domain, retry, refund, and OpenAPI checks. At the latest local run (2026-12-17, Python 3.13): **48 tests passed** and **86% statement coverage** across `app.domain` and `app.services`; the OpenAPI schema has **41 operations**, all used by the web UI. Acceptance tests derived from the Phase 1 user stories are in `tests/test_phase1_acceptance.py`. The migration/seed smoke test also created **24 business tables**, three billers, and eight runtime settings in SQLite. Python 3.12 is the target container runtime; the Compose/PostgreSQL/RabbitMQ stack still requires team-machine verification.

These local tests use SQLite and fake biller adapters. Docker, PostgreSQL Compose, RabbitMQ delivery, GitHub Actions, and the 100-payments/second load target still need to be run on a machine with Docker and the team's GitHub repository. Do not describe those external runs as green until the actual outputs are attached.

## Notes added in the final review

- `docs/requirements.md` and `docs/design/*.puml` hold the Phase 1 requirements and UML sources.
- The TopUpNet callback needs the header `X-Callback-Secret` (default `local-topupnet-callback-secret`, set `TOPUPNET_CALLBACK_SECRET`). The admin Tools tab simulator sends it for you.
- The AquaCo mock waits 2-4 s per call, as the brief requires (set `AQUACO_MIN_DELAY_SECONDS` / `AQUACO_MAX_DELAY_SECONDS` to `0` for fast tests).
- Phone-only sign-in in the web UI is demo-only.

## Deployment and rollback

- Full stack: `compose.yaml`
- CI: `.github/workflows/ci.yml`
- Self-hosted-runner deployment: `.github/workflows/deploy.yml`
- Manual deployment: `scripts/deploy-local.sh`
- Rollback: `scripts/rollback-local.sh`
- Load-test account provisioning: `scripts/provision-load-users.py`
- Load test: `scripts/load-test.js`

A self-hosted GitHub Actions runner must be installed on the team's Docker machine before the deployment workflow can work. Instructions are in `docs/operations/deployment-runbook.md`.

## Project documentation

- Final report: `docs/PHASE2_FINAL_REPORT.md` and `docs/PHASE2_FINAL_REPORT.pdf`
- ElectroCo API v2 change: `docs/electroco-v2-change.md`
- Deployment comparison: `docs/deployment-comparison.md`
- 8-minute demo guide: `docs/demo-script.md`
- Phase 2 prompt log: `docs/phase2-prompt-log.md`
- Test/coverage evidence: `docs/test-evidence.md`
- Known limitations and handover: `docs/limitations-and-handover.md`

## Important business rules retained from Phase 1

- Basic customer daily limit: EGP 5,000; verified customer daily limit: EGP 30,000.
- Single payment amount: EGP 5 to EGP 10,000.
- Daily consumption is based on bill amount plus service fee and reserves quota for held/sent/unknown/completed payments.
- Fees: electricity/water fixed EGP 2.50; mobile 1.5% with EGP 1 minimum; internet tiered rule is implemented in the fee strategy.
- Agent commission: 40% of the actual service fee, on completion only. A zero-fee promotion means zero commission.
- Live biller timeout: 10 seconds; an unknown payment keeps its funds held and is never automatically refunded.
- Unknown retries: after 1, 5, and 15 minutes, up to three attempts.
- Payment `Completed` is final. A refund of a completed payment is a separate approved `RefundRequest` and compensating ledger credit; it does not rewrite `Payment.status`.
- Timestamps are stored in UTC; PayLink daily windows use `Africa/Cairo`.
- Agent-wallet daily cap is configurable because the Student Brief did not specify a numeric value; the team's configured default must be confirmed.
