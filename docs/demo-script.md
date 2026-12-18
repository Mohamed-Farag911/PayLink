# PayLink Phase 2 - 8-Minute Demo Script

| Time | What to show | Expected explanation |
|---|---|---|
| 0:00-0:40 | `docker compose ps`; open `/docs` | Show API, PostgreSQL, RabbitMQ, mock billers, and worker containers. Swagger is the API contract. |
| 0:40-1:30 | `POST /api/v1/accounts`, then wallet top-up | Registration creates an account and wallet. Top-up writes an append-only ledger credit. |
| 1:30-2:10 | `GET /api/v1/billers`, then `POST /api/v1/inquiries` | Catalog exposes active billers/required fields; inquiry returns bill amount, fee, and total. |
| 2:10-3:10 | `POST /api/v1/payments`; inspect payment and ledger | Explain idempotency, wallet row lock, fraud checks, hold-before-dispatch, biller adapter, and capture. |
| 3:10-4:00 | Repeat payment with same key; then altered request with same key | First repeat returns original result; changed payload returns 409. One payment/charge only. |
| 4:00-4:50 | Use an AquaCo refusal reference beginning `FAIL` | Show `SentToBiller -> Failed -> Refunded`, held-funds release ledger entry, and customer notification event. |
| 4:50-5:35 | Use an ElectroCo `SLOW...` meter reference | Show 10-second timeout -> Unknown, hold remains, and retry scheduling. Do not claim a final refund. |
| 5:35-6:20 | Show TopUpNet callback / notifications worker | Show accepted response then callback completion; demonstrate duplicate callback is ignored/logged. |
| 6:20-7:00 | Upload settlement CSV; inspect report | Worker checks settlement vs local records and raises discrepancy items without silently changing payment state. |
| 7:00-8:00 | GitHub Actions and deployment workflow | Show actual green CI run and self-hosted Compose deployment/health check. Mention the rollback procedure. |

Before recording, prepare demo accounts and funded wallets to avoid spending time entering setup data. Use `.env` development secrets only. Record the CI/Deployment screens from the team's actual GitHub repository; a locally created workflow file alone is not evidence of a green remote pipeline.
