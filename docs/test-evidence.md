# Test and Coverage Evidence

## Latest local run

Command:

```bash
pytest -q --cov=app.domain --cov=app.services --cov-report=term-missing
```

Result in the development container on 2026-12-17:

- **48 passed**
- **86% statement coverage** (707 statements) across `app.domain` and `app.services`
- Python runtime used for this local run: **3.13.5** (the Docker target is Python 3.12)
- Alembic + seed smoke check: **24 business tables**, **3 billers**, and **8 runtime settings** created in SQLite
- OpenAPI schema: **41 REST operations**
- Lint: `ruff check .` passes with the pinned rule set in `ruff.toml`
- Target from the Student Brief: at least 70% line coverage on domain logic.

This is local evidence from SQLite-backed tests and fake adapters. The Alembic migration and seed were separately smoke-tested against a temporary SQLite database. The CI workflow is configured to run the suite against a PostgreSQL service and enforce a 70% coverage floor. That remote workflow has not yet been run in the team's GitHub repository.

## Test mapping

| Test | Student Brief scenario / behavior |
|---|---|
| `test_hard_case_1_idempotent_retry_returns_original_payment` | Hard Case 1 - replay returns same payment and only one hold |
| `test_hard_case_2_timeout_becomes_unknown_and_hold_remains` | Hard Case 2 - timeout keeps funds held |
| `test_hard_case_3_aquaco_refusal_fails_then_releases_hold` | Hard Case 3 - refusal releases held funds |
| `test_hard_case_4_concurrent_payments_do_not_overdraw` | Hard Case 4 - concurrent wallet debits do not overdraw |
| `test_hard_case_5_notification_outage_retries_then_marks_undelivered` | Hard Case 5 - provider failure does not reverse payment; four attempts |
| `test_hard_case_6_duplicate_topupnet_callback_is_ignored` | Hard Case 6 - duplicate callback ignored and audit logged |
| `test_hard_case_7_reconciliation_flags_status_mismatch_without_mutating_payment` | Hard Case 7 - discrepancy flagged without rewriting payment |
| `test_hard_case_8_new_biller_uses_integration_factory_without_payment_changes` | Hard Case 8 - new biller registered through integration factory |
| `test_completed_payment_refund_is_compensating_credit_and_does_not_change_payment_state` | Phase 1 team decision - Completed stays final |
| `test_retry_worker_exhausts_three_unknown_retries_without_refund` | Unknown retry sequence and no automatic refund |
| `test_openapi_exposes_at_least_twenty_rest_endpoints` | OpenAPI endpoint minimum |
| `test_admin_can_change_daily_limit_without_redeploying` | FR-24 - persisted runtime setting changes fraud behavior without a code deployment |
| `test_admin_can_disable_service_without_redeploying` | FR-6 - service can be disabled through the admin catalog API |
| `test_agent_wallet_pays_and_receives_forty_percent_commission` | FR-17 / team decision - agent wallet pays and receives 40% of actual fee on completion |
| `test_admin_runtime_limit_validation_and_settings_listing` | FR-24 - lists configurable settings and rejects invalid, non-finite, and unsupported values |
| `tests/test_phase1_acceptance.py` (13 tests) | Phase 1 scenarios: US-01 (400 + field errors, 409), US-02, US-04 (403), US-06, US-08 (clear biller error, no hold), US-09, US-10 (409 on changed payload), US-14 (callback secret), US-18, US-19 (sixth attempt blocks 10 min), US-20, US-24 |
| `tests/test_biller_errors.py` | Customer-safe biller error mapping, no internal URL/host leaked |
| `tests/test_mock_billers.py` | AquaCo mock accepts raw XML, answers `text/xml`, and takes 2-4 s |
| `tests/test_frontend_support.py` | Phone lookup, CORS preflight, admin refund/biller lists |
| Domain tests | Decimal/piasters, fixed/percentage/tiered fees, promotions, and valid/invalid payment transitions |

## TDD evidence limitation

Tests are implemented and passing, but a generated package cannot manufacture authentic test-first Git history. The team must create/retain at least three genuine red -> green -> refactor commit sequences in the actual shared Git repository (for example: wallet hold concurrency, idempotency, and callback deduplication). Include links or commit hashes in the final report. Do not claim these sequences exist until the Git log proves it.

## Not yet verified in this environment

- PostgreSQL-specific `SELECT FOR UPDATE` behavior across multiple API processes.
- RabbitMQ broker publishing/consumption under Docker Compose.
- Docker image builds and Compose health checks.
- CI and self-hosted deployment run on GitHub.
- 100 payments/second for 60 seconds performance target.

## Performance test setup

`python scripts/provision-load-users.py --count 300` creates verified test customers with funded wallets on the local stack. Set `PAYLINK_ACCOUNT_IDS` to the comma-separated file content in `.load-test-account-ids`, then run `k6 run scripts/load-test.js`. This load test is for a local/mock environment only. The expected 100 payments/second for 60 seconds must be measured and the actual throughput, HTTP error rate, and p95 latency recorded after execution.
