# PayLink - Requirements Pack (Phase 1, carried into the final tag)

Source: *PayLink Phase 1 Requirements & Design Pack, final revised version v1.0, 25 November 2026*, prepared from the Student Brief. Editable diagram sources are in [`docs/design/`](design/). The status column at the end of each story points to the automated test that proves it.

## 1. Problem summary

PayLink is a digital-wallet and bill-payment backend for customers using the mobile application and agents using shop terminals. Customers inquire about and pay electricity, water, mobile top-up and internet bills from a wallet. PayLink earns configurable service fees and pays a commission to agents for eligible completed agent payments. Because the system holds customer funds it must prevent double charges and negative balances, use exact decimal arithmetic, record every money movement in an append-only ledger, reserve funds before contacting a biller, and follow the prescribed payment lifecycle. It must isolate different biller protocols, handle asynchronous outcomes, survive provider failures and reconcile biller settlement data.

## 2. Stakeholders

| Stakeholder | Goals and main interactions |
|---|---|
| End customer (Basic / Verified) | Register, view wallet balances/history, top up, browse billers, inquire/pay bills, receive SMS/push notifications, request eligible refunds |
| PayLink agent | Cash top-ups and walk-in bill payments; earns commission on completed agent payments |
| External billers | Answer inquiries, accept/refuse payments, send asynchronous callbacks, provide settlement information |
| System administrator | Manage billers/services; configure fees, limits and promotions; view daily totals |
| Customer support employee | Search payments, view full history, block/unblock accounts, review reconciliation discrepancies, approve/reject refund requests |
| PayLink management & finance | Monitor daily payment totals, fee income, agent commissions, failures, reconciliation results |
| Regulators & auditors | Inspect immutable audit trails, wallet custody controls, verification tiers, exact financial records |
| Engineering & DevOps | Build, test, deploy and extend the modular backend and biller integrations |

## 3. Modules

| Module | Responsibility |
|---|---|
| Accounts & Wallet | Customers, agents, verification levels, wallets, ledger entries, holds, top-ups, refunds |
| Biller Catalog | Billers, services, required input fields, min/max amounts, active/disabled status |
| Payment Processing | Payment lifecycle, idempotency, orchestration of the payment steps |
| Biller Integration | One adapter per biller; protocol translation, timeouts, retries, callbacks, optional batch |
| Fees & Commissions | Fixed, percentage, tiered, promotional fees; agent commission |
| Notifications | SMS, push, optional email, templates, delivery status, retries |
| Fraud Checks (extra) | Account status, amount/daily limits, velocity rules |
| Reconciliation (extra) | Nightly settlement comparison and discrepancy reporting |

## 4. Business rules and payment lifecycle

| Rule | Value / behaviour |
|---|---|
| Daily payment limit | 5,000 EGP/day Basic; 30,000 EGP/day Verified (agent wallet limit is configurable: `agent_daily_limit_egp`) |
| Single payment | Minimum 5 EGP, maximum 10,000 EGP |
| Electricity and water fee | Fixed 2.50 EGP |
| Mobile top-up fee | 1.5% of the bill amount, minimum 1 EGP |
| Internet fee | 2 EGP up to 200 EGP; 4 EGP above 200 EGP |
| Promotion | Zero fee for one selected biller during configured start/end dates |
| Agent commission | 40% of the actual service fee, credited to the agent wallet when the payment completes |
| Velocity | More than five payments in 60 seconds blocks the account for 10 minutes |
| Biller timeout | 10 seconds for live billers; the result then becomes Unknown |
| Unknown retry | Re-query after 1, 5 and 15 minutes (up to three retries), then await reconciliation |
| Notification retry | A failed SMS/email is retried three times, then marked Undelivered; SMS and push are required on completion/failure |
| Money precision | Exact decimal types only; never floating point |

**Lifecycle invariant:** `Initiated -> FundsHeld -> SentToBiller -> Completed / Failed / Unknown`; `Initiated -> Rejected`; `Unknown -> Completed / Failed`; `Failed -> Refunded`. Completed, Rejected and Refunded are final. Unknown is never automatically refunded; held funds stay reserved until the outcome is definitive. See [`design/payment-state-diagram.puml`](design/payment-state-diagram.puml).

## 5. Functional requirements and priorities

19 Must, 7 Should, 2 Could (as in the Student Brief).

| ID | Requirement | Module | Priority |
|---|---|---|---|
| FR-1 | A customer can register and receives a Basic verification level | Accounts & Wallet | Must |
| FR-2 | A customer account can be upgraded to Verified, which raises the daily limit | Accounts & Wallet | Should |
| FR-3 | A customer can view available and held wallet balances and transaction history | Accounts & Wallet | Must |
| FR-4 | A customer can top up the wallet using a simulated card or agent cash | Accounts & Wallet | Must |
| FR-5 | Every balance change creates a ledger entry; balances are computed from the ledger | Accounts & Wallet | Must |
| FR-6 | An admin can add, edit and disable billers and services | Biller Catalog | Must |
| FR-7 | A customer can see active billers and the input fields each requires | Biller Catalog | Must |
| FR-8 | A customer can run a bill inquiry and see bill amount, fee and total before paying | Payment Processing | Must |
| FR-9 | A customer can pay a bill from the wallet | Payment Processing | Must |
| FR-10 | A repeated request with the same idempotency key returns the original result | Payment Processing | Must |
| FR-11 | A payment follows only the lifecycle transitions of Student Brief section 2.5 | Payment Processing | Must |
| FR-12 | Funds are held before the biller is called and released if the payment fails | Payment Processing / Accounts & Wallet | Must |
| FR-13 | A timed-out payment becomes Unknown and is re-queried according to the retry rules | Biller Integration | Must |
| FR-14 | The system accepts asynchronous TopUpNet callbacks and ignores duplicates | Biller Integration | Must |
| FR-15 | At least three billers with different formats (ElectroCo, AquaCo, TopUpNet); NetCo optional | Biller Integration | Must |
| FR-16 | Fees follow fixed, percentage, tiered and promotion rules | Fees & Commissions | Must |
| FR-17 | An agent can pay on behalf of a customer and earns 40% of the service fee as commission | Fees & Commissions | Should |
| FR-18 | Payments outside single-payment bounds or the account daily limit are rejected with a clear reason | Fraud Checks | Must |
| FR-19 | More than five payments in 60 seconds blocks the account for 10 minutes | Fraud Checks | Should |
| FR-20 | Support can search a payment by reference and view its full history | Support / Payment Processing | Must |
| FR-21 | A support employee can block and unblock customer accounts | Accounts & Wallet | Should |
| FR-22 | A customer receives SMS and push notifications on completion and failure | Notifications | Must |
| FR-23 | Failed notifications are retried three times then marked Undelivered | Notifications | Should |
| FR-24 | An admin can edit fee and limit values without redeploying | Configuration | Should |
| FR-25 | Every money movement and admin action is written to an audit log | Cross-cutting audit | Must |
| FR-26 | The system generates a daily reconciliation discrepancy report from settlement data | Reconciliation | Should |
| FR-27 | A customer can request a refund for a completed payment; support approves or rejects it | Payment Processing | Could |
| FR-28 | An admin can view daily totals for payments, fees, commissions and failures by biller | Reporting / Admin | Could |

## 6. User stories and acceptance criteria

Each story maps one-to-one to the functional requirement with the same number (US-n -> FR-n). Scenarios are written Given / When / Then.

### US-01 Register a customer with Basic verification (FR-1, Must)
As a new customer, I want to create a PayLink account and receive a wallet with Basic verification, so that I can start using the service under the Basic daily limit.
- **S1 Successful registration** - *Given* a visitor submits valid credentials with a unique mobile number and email, *when* the request is processed, *then* an ACTIVE customer with BASIC verification is created, a linked wallet starts at zero available/held, the 5,000 EGP daily limit applies, an audit record is written and HTTP 201 is returned.
- **S2 Duplicate identifier** - *Given* an account already uses the phone number or email, *when* another registration uses it, *then* HTTP 409 and no duplicate customer or wallet.
- **S3 Invalid payload** - *Given* required fields are missing or a phone/email is malformed, *when* the endpoint validates the payload, *then* HTTP 400 with field-level validation errors.

### US-02 Upgrade a customer to Verified (FR-2, Should)
As a Basic customer or authorised verification operator, I want an approved upgrade so that the customer receives the 30,000 EGP daily limit.
- **S1 Approved upgrade** - *Given* an ACTIVE BASIC customer with approved verification, *when* the upgrade is applied, *then* the level becomes VERIFIED, the 30,000 EGP limit takes effect and actor/time/reason are audited.
- **S2 Blocked account** - *Given* the account is BLOCKED, *when* an upgrade is submitted, *then* HTTP 409 and the account is unchanged.
- **S3 Already verified** - *Given* the customer is VERIFIED, *when* the upgrade is submitted again, *then* a non-destructive already-verified response and no duplicate state change.

### US-03 View wallet balance and transaction history (FR-3, Must)
- **S1 Balance with active hold** - *Given* a 1,000 EGP top-up and a 352.50 EGP active hold, *when* the balance is requested, *then* 647.50 EGP available and 352.50 EGP held, exact decimal formatting.
- **S2 History** - *Given* top-ups, payments and refunds, *when* a page of history is requested, *then* newest-first paginated items with reference, type, biller, amount, fee, state and UTC timestamp.
- **S3 New wallet** - *Given* no ledger entries, *then* zero balances and an empty history list with HTTP 200.

### US-04 Top up the wallet (FR-4, Must)
- **S1 Successful top-up** - *Given* an ACTIVE, non-blocked wallet with a valid positive amount and supported method, *then* an immutable credit ledger entry is created, the available balance rises by the exact amount, and a reference and audit record are returned.
- **S2 Invalid amount** - non-positive or over-precise amount -> HTTP 400, no ledger entry.
- **S3 Blocked customer** - BLOCKED account -> HTTP 403, no credit posted.

### US-05 Immutable ledger and ledger-derived balances (FR-5, Must)
- **S1 Ledger-derived balances** - available and held equal the exact sums of ledger deltas; no direct balance overwrite.
- **S2 Exact arithmetic and immutability** - fractional piasters use fixed-point decimals and a documented rounding rule; existing ledger entries cannot be updated or deleted.
- **S3 Concurrent holds** - with 400 EGP available and two simultaneous 350 EGP requests, a database transaction with wallet-row locking allows one hold; the other is rejected and the balance never goes negative.

### US-06 Manage billers and utility services (FR-6, Must)
- **S1 Add biller/service** - unique code, display name, protocol, required fields, limits and adapter key are persisted as active, appear in the catalog and are audited.
- **S2 Edit metadata** - new inquiries use the updated definition; the change is audited.
- **S3 Disable biller** - new inquiries/payments are rejected clearly; in-flight payments follow their lifecycle; other billers keep working.

### US-07 Browse billers and required input fields (FR-7, Must)
- **S1 Active catalog** - only ACTIVE billers are returned with service type, limits and required input-field definitions.
- **S2 Service details** - the response includes field names, data types, validation rules and the effective fee policy.

### US-08 Run a bill inquiry and preview the total (FR-8, Must)
- **S1 Successful inquiry** - the inquiry is stored; bill amount, calculated fee, total, biller reference and expiry time are returned.
- **S2 Biller inquiry failure** - the customer receives a clear biller-specific error and no payment or wallet hold is created.

### US-09 Pay a bill from a wallet (FR-9, Must)
- **S1 Successful payment** - one payment is created, funds are held before biller dispatch, the biller result is processed, the final state and receipt are returned, no duplicate charge.
- **S2 Insufficient funds** - rejected with a clear reason and no biller request is sent.

### US-10 Idempotent payment requests (FR-10, Must)
- **S1 Exact retry** - same account, key and request hash -> the original payment is returned; no new payment, hold or biller call.
- **S2 Key reused with changed payload** - HTTP 409; the original payment is unchanged.

### US-11 Enforce the payment lifecycle (FR-11, Must)
- **S1 Allowed transitions** - only the Student Brief 2.5 transitions are accepted and the transition history is recorded.
- **S2 Forbidden transition** - from Completed, Rejected or Refunded (or an event not allowed from the current state) the operation is rejected, the status is unchanged and the violation is logged.

### US-12 Hold funds before dispatch and release on confirmed failure (FR-12, Must)
- **S1 Hold before dispatch** - total (bill + fee) moves from available to held in one database transaction before any biller request.
- **S2 Confirmed refusal** - the held amount is released through ledger entries and the payment reaches Refunded.
- **S3 Unknown outcome** - the held amount remains held; no automatic refund.

### US-13 Retry payments with an Unknown result (FR-13, Must)
- **S1 Retry schedule** - re-query after 1, 5 and 15 minutes (three retries), then wait for reconciliation.
- **S2 Resolve outcome** - Unknown moves to Completed or Failed by the lifecycle; held funds are settled or released only when safe.

### US-14 Process asynchronous TopUpNet callbacks safely (FR-14, Must)
- **S1 First callback** - a valid, authenticated callback with a new callback identifier resolves the payment once and is audited.
- **S2 Duplicate callback** - the duplicate is ignored; no second ledger movement or notification; the duplicate is logged.

### US-15 Integrate the required billers through separate adapters (FR-15, Must)
- **S1 Required integrations** - ElectroCo uses REST/JSON (under one second); AquaCo uses SOAP-style XML over HTTP (2-4 seconds, rejects payments above the bill amount); TopUpNet uses REST, replies "accepted" first, then sends a later success/failed callback. Each adapter normalises outcomes to the common domain result.
- **S2 NetCo optional batch** - payments are exported as CSV and the result file can be imported; NetCo is an optional extension.

### US-16 Calculate fees and apply promotions (FR-16, Must)
- **S1 Fixed fee** - electricity/water without promotion = exactly 2.50 EGP.
- **S2 Percentage and tiered fees** - mobile 1.5% with 1 EGP minimum; internet 2 EGP up to 200 EGP and 4 EGP above.
- **S3 Promotion** - during an active promotion for the chosen biller the effective fee is zero.

### US-17 Agent pays on behalf of a customer (FR-17, Should)
- **S1 Agent payment success** - the agent wallet is the payer, beneficiary details are retained, and on Completed the agent wallet receives 40% of the actual service fee.
- **S2 No commission on failed/zero-fee payments** - a failed payment or a zero-fee promotion yields zero commission.

### US-18 Enforce single-payment and daily limits (FR-18, Must)
- **S1 Single-payment bounds** - below 5 EGP or above 10,000 EGP -> rejected with a clear reason, no biller dispatch.
- **S2 Daily tier limit** - a payment that would exceed 5,000 EGP (Basic) or 30,000 EGP (Verified) is rejected with the limit; the policy is applied before the hold.

### US-19 Apply the velocity rule (FR-19, Should)
- **S1 Velocity threshold** - after five attempts in a rolling 60 seconds the sixth is rejected and the account is temporarily blocked for 10 minutes.
- **S2 Block expiry / manual block** - a temporary block expires automatically; a manual support block remains until support unblocks.

### US-20 Search payments by reference and view full history (FR-20, Must)
- **S1 Found payment** - details, biller, amount breakdown, state, transition history, retry/callback events and timestamps.
- **S2 Unknown reference** - a not-found response that exposes no other customer's payment.

### US-21 Block and unblock customer accounts (FR-21, Should)
- **S1 Manual block/unblock** - status updated, actor/time/reason audited; blocked accounts cannot initiate wallet operations.
- **S2 Differentiate temporary velocity block** - manual blocking is distinguished from the 10-minute velocity block and cannot be silently cleared by expiry.

### US-22 Notify customers on completion or failure (FR-22, Must)
- **S1 Completion/failure notification** - SMS and push are queued with a clear result, reference and amount; email is an optional extra channel.
- **S2 Provider outage** - the payment result is not rolled back or blocked by a notification outage; delivery is retried separately.

### US-23 Retry failed notifications (FR-23, Should)
- **S1 Retry exhausted** - up to three retries after the initial attempt, then UNDELIVERED with the final error and attempt count.
- **S2 Successful retry** - the notification is marked SENT and no further retry is scheduled.

### US-24 Update fees and limits without redeployment (FR-24, Should)
- **S1 Runtime configuration update** - new inquiries use the new effective configuration without redeploying; the action is audited.
- **S2 Preserve existing transaction snapshot** - historical inquiry/payment values remain unchanged.

### US-25 Record immutable audit entries (FR-25, Must)
- **S1 Financial/admin audit** - top-up, hold, capture, release, refund, fee/commission movement or admin/support action -> immutable audit record with actor, role, action, entity reference, UTC time and reason.
- **S2 Atomicity** - a failed financial mutation rolls back with neither a partial ledger movement nor a misleading success audit.

### US-26 Run nightly settlement reconciliation (FR-26, Should)
- **S1 Generate report** - records are matched by stable payment/biller reference and amount/status; the report lists matched items and every discrepancy.
- **S2 Flag mismatch** - an unknown, missing or mismatched payment is retained for support review and an Unknown payment is not auto-refunded without definitive evidence.

### US-27 Request a refund for a completed payment (FR-27, Could)
- **S1 Request and approval** - a separate RefundRequest is approved and a compensating credit ledger entry is posted; the Payment stays Completed.
- **S2 Rejection / duplicate protection** - an invalid, already-fully-refunded or rejected request posts no credit and leaves the payment state unchanged.

### US-28 View daily operational and financial totals (FR-28, Could)
- **S1 Daily summary** - payment counts/amounts, fee income, agent commissions and failures grouped by biller.
- **S2 Consistent totals** - the report uses a defined Africa/Cairo business date while event timestamps stay UTC; totals are traceable to source records.

## 7. Non-functional requirements

| ID | Quality | Measurable target | Verification |
|---|---|---|---|
| NFR-1 | Correctness | Zero double charges and zero negative balances under duplicate/idempotent/concurrent requests; zero floating-point money | Duplicate, callback, concurrency and ledger-invariant tests |
| NFR-2 | Performance | 100 payments/second for 60 seconds (6,000 payments) against the mock billers | k6 load test (`scripts/load-test.js`) on Docker Compose |
| NFR-3 | Resilience | A biller outage must not stop other billers; live calls time out at 10 s and become Unknown; a notification outage must not roll back a payment | Fault-injection tests (12 s delay, notification outage) |
| NFR-4 | Modifiability | Adding a biller touches only Biller Integration and configuration; the ElectroCo v2 change touches no other module; fee/limit changes need no redeploy | Changed-file diff (`docs/electroco-v2-change.md`) and runtime-config test |
| NFR-5 | Auditability | 100% of money movements and admin/support actions have an immutable actor/time/action/reason record | Integration tests comparing mutations with audit rows |
| NFR-6 | Testability | At least 70% line coverage on domain logic, measured in CI; all eight hard cases automated | GitHub Actions coverage report (`--cov-fail-under=70`) |
| NFR-7 | Data integrity and lifecycle safety | Wallet available/held always equal ledger-derived sums; no illegal state transition is persisted | Ledger-invariant, forbidden-transition and reconciliation tests |

## 8. Hard-case traceability

| # | Hard case | Stories / NFRs | Required outcome | Automated test |
|---|---|---|---|---|
| 1 | Duplicate payment request / slow network | US-10, NFR-1 | Same key and payload returns the original result; no second payment or debit | `test_hard_case_1_*` |
| 2 | ElectroCo answers after 12 s | US-12, US-13, NFR-3, NFR-7 | After the 10 s timeout the payment is Unknown and the hold remains | `test_hard_case_2_*` |
| 3 | AquaCo refusal | US-12, US-15, US-22, NFR-3 | Failed -> Refunded, hold released through the ledger, clear failure notice | `test_hard_case_3_*` |
| 4 | Concurrent payments exceed funds | US-05, US-12, NFR-1, NFR-7 | Wallet row lock: one succeeds, balance never negative | `test_hard_case_4_*` |
| 5 | SMS provider down | US-22, US-23, NFR-3 | Payment unaffected; notification retried then Undelivered | `test_hard_case_5_*` |
| 6 | TopUpNet callback twice | US-14, NFR-1 | Result processed once; duplicate ignored and logged | `test_hard_case_6_*` |
| 7 | Settlement contradicts local Failed | US-26, NFR-7 | Discrepancy stored for support; no silent rewrite or auto-refund | `test_hard_case_7_*` |
| 8 | A new biller is onboarded | US-15, NFR-4 | Only a new adapter and configuration are added | `test_hard_case_8_*` |

Beyond the eight hard cases, `tests/test_phase1_acceptance.py` encodes acceptance scenarios from stories US-01, 02, 04, 06, 08, 09, 10, 14, 18, 19, 20 and 24 directly.

## 9. Ambiguities, questions and decisions

| # | Ambiguity | Decision / rationale |
|---|---|---|
| 1 | Does the daily limit count the bill or bill plus fee, and do pending payments reserve quota? | Count the total debited (bill + fee) across FundsHeld, SentToBiller, Unknown and Completed; release the quota when a payment is Failed/Refunded |
| 2 | How can FR-27 refund a Completed payment if Completed is final? | Keep Completed final; model FR-27 as a separate RefundRequest plus a compensating ledger credit; `Payment.status` stays Completed |
| 3 | Which wallet pays for an agent-assisted walk-in payment? | The agent wallet is the payer; the walk-in customer is kept as beneficiary/reference when supplied; the agent receives 40% of the actual fee on Completed only; the Brief gives no numeric agent daily limit so it is configurable and must be confirmed (`agent_daily_limit_egp`) |
| 4 | What if an idempotency key is reused with a different request? | Store a request hash with (payer wallet/account, key); same hash returns the original, a different hash returns HTTP 409 |
| 5 | How is the velocity window measured? | Rolling 60 seconds; the sixth attempt is rejected and the account is temporarily blocked for 10 minutes; expiry is automatic unless a separate manual support block exists |
| 6 | What commission applies during a zero-fee promotion? | 40% of the actual charged fee, therefore zero |
| 7 | Which timezone defines daily limits and settlement cut-offs? | Persist timestamps in UTC; calculate PayLink business-day windows in Africa/Cairo |
| 8 | How are simultaneous wallet holds serialised? | A database transaction with a pessimistic row lock on the wallet while checking funds and appending hold ledger entries |

**Open confirmation:** the Student Brief does not define a numeric daily limit for agent wallets. The design leaves it configurable; the team must confirm and document the value before final submission.

## 10. Technical and architecture constraints

- Implementation baseline: Python FastAPI with PostgreSQL; stack fixed after Phase 1.
- Relational database with at least 10 tables and repository-managed schema migrations (the final schema has 24 tables, see `design/database-erd.puml`).
- At least 20 REST endpoints documented with OpenAPI (the final API has 41 operations).
- An asynchronous flow: TopUpNet callbacks, plus Notifications and Reconciliation on RabbitMQ through a transactional outbox in Phase 2.
- At least five design patterns used for real reasons - see `docs/patterns/design-patterns.md`.
- Layered / hexagonal modular monolith, evolved for Notifications and Reconciliation - see `docs/adr/`.
- Dockerfiles, one `docker compose` file for application, database, broker and mock billers, and GitHub Actions for build, lint, tests, coverage, image build and local deployment.
- Unit tests, API/database integration tests and one automated test per hard case.

## 11. Cross-diagram invariants

- Wallet available/held balances are calculated from append-only ledger deltas; there are no independently writable balance columns.
- Every Payment has exactly one payer wallet and one BillerService. Agent-assisted payments use the agent wallet as payer; customer details, if provided, are kept as beneficiary/reference.
- A live-biller timeout produces Unknown and leaves money held. Only a definitive refusal/failure permits the hold-release flow.
- Completed is a final Payment state. A refund request for a completed payment is separate and posts a compensating credit only after support approval.
- Idempotency is unique per payer wallet/account and key; a stored request hash rejects changed-payload reuse with HTTP 409.
- Money columns use DECIMAL fixed-point types. Timestamps are stored in UTC; daily business windows are calculated in Africa/Cairo.
