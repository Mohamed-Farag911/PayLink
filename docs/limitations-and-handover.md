# Limitations and Handover Checklist

This is a complete educational Phase 2 implementation baseline, but the following team/environment tasks remain before claiming a fully verified course submission.

- [ ] Run `docker compose up --build -d` on a machine with Docker Desktop/Engine; confirm all services become healthy.
- [ ] Verify PostgreSQL migration and seed logs, and run API smoke calls from the team machine.
- [ ] Configure a GitHub **self-hosted runner** on the team Docker host before expecting `deploy.yml` to deploy on `main`.
- [ ] Push the branch to the actual team repository; get peer review; run CI and retain the green Actions URL.
- [ ] Create real test-first commit sequences for at least three features and add commit hashes to `docs/test-evidence.md`.
- [ ] Execute `scripts/load-test.js` in a suitable test environment and record achieved throughput, error rate, and p95 latency. Do not infer 100 TPS from unit tests.
- [ ] Record the eight-minute demo video from the real deployment.
- [ ] Confirm the team’s agent-wallet daily limit; the Student Brief does not give a numeric value. It is environment-configurable.
- [ ] Replace local mock SMS/PUSH provider with a real provider only if the course requires external delivery; secrets must be supplied outside source control.
- [ ] Replace shared admin header with proper authentication/authorization before any real deployment.
- [ ] Decide whether an approved refund of an agent-assisted payment should claw back the previously credited agent commission. The Phase 1 brief/decisions do not explicitly define this; current implementation credits the payer wallet for the total amount and leaves the commission record intact.
- [ ] The web front end signs in by phone number only (`GET /accounts/lookup/by-phone`). This is a demo convenience with no password or token; replace it with real authentication before any real use.
- [ ] The TopUpNet callback is protected by a shared secret (`X-Callback-Secret`, env `TOPUPNET_CALLBACK_SECRET`). The default is a local-dev value; set a real secret outside source control.
- [ ] Add production-grade rate limiting, TLS termination, secret manager, structured logging/metrics, alerting, broker DLQ, retention, backup, and disaster-recovery tests for any production-like use.

The current code uses a mock notification gateway and mock biller endpoints because no external provider credentials were supplied. The API is intended for local project demonstration, not for processing real customer funds.
