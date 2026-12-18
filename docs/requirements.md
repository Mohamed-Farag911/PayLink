# PayLink - Phase 1 Requirements Specification
| ID       | Name                  |
|----------|-----------------------|
| 20240522 | Mohamed Fouad Abdelmoneim |
| 20240520 | Mohamed Farag Fawzi   |
| 20240257 | Seif Ahmed Abdelaziz  |
| 20242315 | Mahmoud Seif-Eldin    |

## 1. Problem Summary
PayLink is a digital-wallet and bill-payment backend for customers using the app and agents using shop terminals. It supports bill inquiry and payment for electricity, water, mobile top-up, and internet services. PayLink charges configurable service fees and pays agent commission when applicable. Since the platform holds wallet funds, it must prevent duplicate charges and negative balances, reserve funds before dispatch, apply exact decimal arithmetic, follow the prescribed payment lifecycle, integrate different biller protocols, and reconcile payment records against settlement data.

## 2. Stakeholders
| Stakeholder | Goal / interaction |
|---|---|
| End Customer (Basic / Verified) | Register, view balance/history, top up, inquire, pay bills, receive notifications, and request eligible refunds. |
| PayLink Agent | Process customer cash top-ups and walk-in bill payments; receive commission on completed agent payments. |
| External Billers | Provide inquiries, accept/reject payments, send asynchronous callbacks, and provide settlement information. |
| System Administrator | Manage billers/services and update fee, limit, and promotion configuration; view daily totals. |
| Customer Support Employee | Search payment history, block/unblock accounts, review reconciliation discrepancies, and approve/reject refund requests. |
| PayLink Management & Finance | Monitor payment totals, service-fee income, agent commissions, failures, and reconciliation outcomes. |
| Financial Regulators & Auditors | Review immutable audit trails, wallet custody controls, verification tiers, and exact financial records. |
| Engineering & DevOps Team | Build, test, containerize, deploy, and extend the modular backend and biller integrations. |

## 3. Scope and modules
The required core modules are Accounts & Wallet, Biller Catalog, Payment Processing, Biller Integration, Fees & Commissions, and Notifications. Fraud Checks and Reconciliation are explicitly identified as extra modules in the Student Brief but are included in this design because they are also required by the listed functional requirements. Each module should expose a clear interface and have its own tests.

## 4. Business Rules and Constraints
| Rule | Required value / behavior |
|---|---|
| Daily payment limit | Basic customer: 5,000 EGP/day; Verified customer: 30,000 EGP/day. |
| Single payment | Minimum 5 EGP; maximum 10,000 EGP. |
| Electricity and water fee | Fixed 2.50 EGP. |
| Mobile top-up fee | 1.5% of bill amount, minimum 1 EGP. |
| Internet fee | 2 EGP for amounts up to 200 EGP; 4 EGP above 200 EGP. |
| Promotion | Fee is zero for one configured biller during configurable start and end dates. |
| Agent commission | 40% of the actual service fee, credited to the agent wallet only when payment completes. |
| Velocity | More than five payments in 60 seconds blocks the account for 10 minutes. |
| Biller timeout | 10 seconds for live billers; timeout transitions to Unknown. |
| Unknown retries | Re-query after 1, 5, and 15 minutes, up to three retries, then wait for reconciliation. |
| Notification retry | Retry a failed SMS/email up to three times, then mark it Undelivered. The project also requires SMS and push on completion/failure. |
| Money precision | Use exact decimal types, never floating point. |

### Payment lifecycle (must match Student Brief Section 2.5)
`Initiated -> FundsHeld -> SentToBiller -> Completed / Failed / Unknown`; `Initiated -> Rejected`; `Unknown -> Completed / Failed`; `Failed -> Refunded`. Completed, Rejected, and Refunded are final. Unknown is never refunded automatically; held funds stay reserved until the biller outcome is definitive.

## 5. Functional Requirements Prioritization
| ID | Requirement | Module | Priority |
|---|---|---|---|
| FR-1 | A customer can register and receives a Basic verification level. | Accounts & Wallet | Must |
| FR-2 | A customer account can be upgraded to Verified, which raises the daily limit. | Accounts & Wallet | Should |
| FR-3 | A customer can view available and held wallet balances and transaction history. | Accounts & Wallet | Must |
| FR-4 | A customer can top up the wallet using a simulated card or agent cash. | Accounts & Wallet | Must |
| FR-5 | Every balance change creates a ledger entry; balances are computed from the ledger. | Accounts & Wallet | Must |
| FR-6 | An admin can add, edit, and disable billers and services. | Biller Catalog | Must |
| FR-7 | A customer can see active billers and the input fields each requires. | Biller Catalog | Must |
| FR-8 | A customer can run a bill inquiry and see bill amount, fee, and total before paying. | Payment Processing | Must |
| FR-9 | A customer can pay a bill from the wallet. | Payment Processing | Must |
| FR-10 | A repeated request with the same idempotency key returns the original result. | Payment Processing | Must |
| FR-11 | A payment follows only the lifecycle transitions defined in Section 2.5 of the Student Brief. | Payment Processing | Must |
| FR-12 | Funds are held before the biller is called and released if the payment fails. | Payment Processing | Must |
| FR-13 | A timed-out payment becomes Unknown and is re-queried according to the retry rules. | Biller Integration | Must |
| FR-14 | The system accepts asynchronous TopUpNet callbacks and ignores duplicate callbacks. | Biller Integration | Must |
| FR-15 | The system supports at least three different biller formats: ElectroCo, AquaCo, and TopUpNet; NetCo is optional. | Biller Integration | Must |
| FR-16 | Fees follow fixed, percentage, tiered, and promotion rules. | Fees & Commissions | Must |
| FR-17 | An agent can pay on behalf of a customer and earns 40% of the service fee as commission. | Fees & Commissions | Should |
| FR-18 | Payments outside single-payment bounds or the account daily limit are rejected with a clear reason. | Fraud Checks | Must |
| FR-19 | More than five payments in 60 seconds blocks the account for 10 minutes. | Fraud Checks | Should |
| FR-20 | Support can search a payment by reference and view its full history. | Support / Payment Processing | Must |
| FR-21 | A support employee can block and unblock customer accounts. | Accounts & Wallet | Should |
| FR-22 | A customer receives SMS and push notifications on completion and failure. | Notifications | Must |
| FR-23 | Failed notifications are retried three times and then marked Undelivered. | Notifications | Should |
| FR-24 | An admin can edit fee and limit values without redeploying. | Configuration | Should |
| FR-25 | Every money movement and admin action is written to an audit log. | Cross-Cutting Audit | Must |
| FR-26 | The system generates a daily reconciliation discrepancy report from settlement data. | Reconciliation | Should |
| FR-27 | A customer can request a refund for a completed payment; support approves or rejects it. | Payment Processing | Could |
| FR-28 | An admin can view daily totals for payments, fees, commissions, and failures by biller. | Reporting / Admin | Could |

Priority totals: **19 Must, 7 Should, and 2 Could**. All 28 requirement IDs and priorities are retained from the Student Brief.

## 6. User Stories and Acceptance Criteria
All acceptance criteria use Given / When / Then and map one-to-one to FR-1 through FR-28.

### US-01: Register a customer with Basic verification
**Mapped requirement:** FR-1  |  **Module:** Accounts & Wallet  |  **Priority:** Must

As a new customer, I want to create a PayLink account and receive a wallet with Basic verification, so that I can start using the service under the Basic daily limit.

**Scenario 1 - Successful registration**
- **Given** a visitor submits valid credentials with a unique mobile number and email
- **When** the registration request is processed
- **Then** an ACTIVE customer with BASIC verification is created, a linked wallet is initialized with zero available and held balances, the configured 5,000 EGP daily limit applies, an audit record is written, and HTTP 201 is returned.

**Scenario 2 - Duplicate identifier**
- **Given** an account already uses the submitted phone number or email
- **When** another registration uses that identifier
- **Then** the request is rejected with HTTP 409 and no duplicate customer or wallet is created.

**Scenario 3 - Invalid payload**
- **Given** required fields are missing or a phone/email is malformed
- **When** the registration endpoint validates the payload
- **Then** the request is rejected with HTTP 400 and field-level validation errors.

### US-02: Upgrade a customer to Verified
**Mapped requirement:** FR-2  |  **Module:** Accounts & Wallet  |  **Priority:** Should

As a Basic-tier customer or authorized verification operator, I want to complete an approved verification upgrade, so that the customer receives the configured 30,000 EGP daily limit.

**Scenario 1 - Approved upgrade**
- **Given** an ACTIVE customer is BASIC and the required verification has been approved
- **When** the upgrade is applied
- **Then** verificationLevel becomes VERIFIED, the configured 30,000 EGP daily limit takes effect, and actor, time, and reason are audited.

**Scenario 2 - Blocked account**
- **Given** the customer account is BLOCKED
- **When** an upgrade is submitted
- **Then** the system rejects the operation with HTTP 409 and leaves the account unchanged.

**Scenario 3 - Already verified**
- **Given** the customer is already VERIFIED
- **When** the same upgrade is submitted again
- **Then** the system returns a non-destructive already-verified response and creates no duplicate state change.

### US-03: View wallet balance and transaction history
**Mapped requirement:** FR-3  |  **Module:** Accounts & Wallet  |  **Priority:** Must

As a authenticated customer, I want to view available funds, held funds, and transaction history, so that I can distinguish spendable funds from funds reserved for pending payments.

**Scenario 1 - Balance with active hold**
- **Given** the wallet has a 1,000 EGP top-up and a 352.50 EGP active hold
- **When** the customer requests the wallet balance
- **Then** the API returns 647.50 EGP available and 352.50 EGP held, with exact decimal formatting.

**Scenario 2 - History**
- **Given** the wallet has top-ups, payments, and refunds
- **When** the customer requests a page of history
- **Then** the API returns newest-first paginated items with reference, type, biller when applicable, amount, fee, state, and UTC timestamp.

**Scenario 3 - New wallet**
- **Given** the wallet has no ledger entries
- **When** the customer requests balance and history
- **Then** the API returns zero balances and an empty history list with HTTP 200.

### US-04: Top up the wallet
**Mapped requirement:** FR-4  |  **Module:** Accounts & Wallet  |  **Priority:** Must

As a customer, I want to add funds using a simulated card or cash through an agent, so that my available wallet balance can cover future payments.

**Scenario 1 - Successful top-up**
- **Given** an ACTIVE, non-blocked wallet receives a valid positive amount and a supported method
- **When** the top-up is processed
- **Then** an immutable credit ledger entry is created, the available balance increases by the exact amount, a top-up reference and audit record are returned.

**Scenario 2 - Invalid amount**
- **Given** the amount is non-positive or has unsupported currency precision
- **When** the top-up is submitted
- **Then** the request is rejected with HTTP 400 and no ledger entry is created.

**Scenario 3 - Blocked customer**
- **Given** the target customer account is BLOCKED
- **When** a top-up is attempted
- **Then** the request is rejected with HTTP 403 and no wallet credit is posted.

### US-05: Maintain an immutable ledger and ledger-derived balances
**Mapped requirement:** FR-5  |  **Module:** Accounts & Wallet  |  **Priority:** Must

As a financial controller / backend engineer, I want every wallet movement to be recorded as an append-only ledger entry, so that balances cannot be silently overwritten or drift from recorded money movements.

**Scenario 1 - Ledger-derived balances**
- **Given** a wallet has a top-up, hold, hold capture or release, and refund entries
- **When** the system calculates the wallet balance
- **Then** available and held balances equal the exact sums of their ledger deltas; no direct balance overwrite is used.

**Scenario 2 - Exact arithmetic and immutability**
- **Given** a fee or commission contains fractional piasters
- **When** an entry is calculated and persisted
- **Then** fixed-point decimal types and a documented rounding rule are used; existing ledger entries cannot be updated or deleted.

**Scenario 3 - Concurrent holds**
- **Given** 400 EGP is available and two simultaneous requests each need 350 EGP
- **When** both requests attempt to hold funds
- **Then** a database transaction with wallet-row locking allows only one hold; the other request is rejected and the balance never becomes negative.

### US-06: Manage billers and utility services
**Mapped requirement:** FR-6  |  **Module:** Biller Catalog  |  **Priority:** Must

As a system administrator, I want to add, edit, and disable billers and service definitions, so that providers can be onboarded or suspended without redeploying the application.

**Scenario 1 - Add biller/service**
- **Given** an admin submits a unique code, display name, protocol, required fields, limits, and adapter key
- **When** the create operation succeeds
- **Then** the biller and service are persisted as active, appear in the catalog, and the actor/action are audited.

**Scenario 2 - Edit metadata**
- **Given** a biller exists in the catalog
- **When** an admin changes field validation or service metadata
- **Then** new inquiries use the updated definition and the change is audited.

**Scenario 3 - Disable biller**
- **Given** a biller is active alongside other active billers
- **When** an admin disables it
- **Then** new inquiries/payments to that biller are rejected clearly, in-flight payments are handled by their existing lifecycle, and other billers continue working.

### US-07: Browse billers and required input fields
**Mapped requirement:** FR-7  |  **Module:** Biller Catalog  |  **Priority:** Must

As a customer, I want to browse active billers and see each service required input fields and limits, so that I can provide valid bill details before inquiry.

**Scenario 1 - Active catalog**
- **Given** some billers are ACTIVE and another is DISABLED
- **When** the customer lists the catalog
- **Then** only active billers are returned with service type, limits, and required input-field definitions.

**Scenario 2 - Service details**
- **Given** a selected service has a current promotion
- **When** the customer requests its details
- **Then** the response includes field names, data types, validation rules, and the effective fee policy.

### US-08: Run a bill inquiry and preview the total
**Mapped requirement:** FR-8  |  **Module:** Payment Processing  |  **Priority:** Must

As a customer or agent, I want to submit the biller-required account reference and retrieve the outstanding bill, so that I can review the bill amount, service fee, and total before paying.

**Scenario 1 - Successful inquiry**
- **Given** the selected biller and service are active and the account reference is valid
- **When** an inquiry is sent to the biller
- **Then** the system stores the inquiry and returns bill amount, calculated fee, total amount, biller reference, and expiry time.

**Scenario 2 - Biller inquiry failure**
- **Given** the biller rejects the reference or is unavailable
- **When** the inquiry is attempted
- **Then** the customer receives a clear biller-specific error and no payment or wallet hold is created.

### US-09: Pay a bill from a wallet
**Mapped requirement:** FR-9  |  **Module:** Payment Processing  |  **Priority:** Must

As a customer, I want to pay an inquired bill using my wallet, so that the bill is paid without charging me twice.

**Scenario 1 - Successful payment**
- **Given** an unexpired inquiry exists, the account is active, and the wallet covers the total
- **When** the customer submits payment
- **Then** one payment is created, funds are held before biller dispatch, the biller result is processed, the final state and receipt are returned, and no duplicate charge occurs.

**Scenario 2 - Insufficient funds**
- **Given** the available wallet balance is less than the total amount
- **When** payment is submitted
- **Then** the payment is rejected with a clear reason and no biller request is sent.

### US-10: Make payment requests idempotent
**Mapped requirement:** FR-10  |  **Module:** Payment Processing  |  **Priority:** Must

As a customer or agent client, I want to safely retry a payment request using the same idempotency key, so that network retries cannot create a second payment or charge.

**Scenario 1 - Exact retry**
- **Given** the same wallet/account, idempotency key, and request payload hash were used before
- **When** the request is repeated
- **Then** the original payment result and reference are returned and no new payment, hold, or biller call is created.

**Scenario 2 - Key reused with changed payload**
- **Given** the idempotency key already exists for a different request hash
- **When** a changed bill/account/amount is submitted with that key
- **Then** the system rejects the request with HTTP 409 and does not alter the original payment.

### US-11: Enforce the payment lifecycle
**Mapped requirement:** FR-11  |  **Module:** Payment Processing  |  **Priority:** Must

As a system, I want every payment to follow only the documented state transitions, so that impossible or unsafe state changes cannot be persisted.

**Scenario 1 - Allowed transitions**
- **Given** a payment is in a state with an allowed next event
- **When** the corresponding event is handled
- **Then** only the transition table in Student Brief Section 2.5 is accepted and the transition history is recorded.

**Scenario 2 - Forbidden transition**
- **Given** a payment is Completed, Rejected, or Refunded, or an event is not allowed from its current state
- **When** an invalid transition is requested
- **Then** the operation is rejected, the status is unchanged, and the violation is logged.

### US-12: Hold funds before dispatch and release on confirmed failure
**Mapped requirement:** FR-12  |  **Module:** Payment Processing / Accounts & Wallet  |  **Priority:** Must

As a system, I want to reserve the total payment amount before calling the biller, so that the wallet cannot spend reserved money and failed payments return funds safely.

**Scenario 1 - Hold before dispatch**
- **Given** fraud checks pass and the wallet has enough available funds
- **When** payment processing begins
- **Then** the total (bill amount plus fee) moves from available to held in one database transaction before any biller request is sent.

**Scenario 2 - Confirmed refusal**
- **Given** the biller refuses a payment and the payment reaches Failed
- **When** failure handling completes
- **Then** the held amount is released through ledger entries and the payment reaches Refunded.

**Scenario 3 - Unknown outcome**
- **Given** the biller times out and the result is not yet known
- **When** the payment reaches Unknown
- **Then** the held amount remains held; no automatic refund is issued.

### US-13: Retry payments with an Unknown result
**Mapped requirement:** FR-13  |  **Module:** Biller Integration  |  **Priority:** Must

As a system scheduler, I want to re-query a biller when a payment times out, so that the system can resolve delayed outcomes without prematurely returning funds.

**Scenario 1 - Retry schedule**
- **Given** a payment is Unknown after the 10-second live-biller timeout
- **When** the retry scheduler runs
- **Then** the system re-queries after 1, 5, and 15 minutes, up to three retries, then waits for reconciliation if still unresolved.

**Scenario 2 - Resolve outcome**
- **Given** a retry or reconciliation gives a definitive biller result
- **When** the result is processed
- **Then** the payment moves from Unknown to Completed or Failed according to the lifecycle, and held funds are settled or released only when safe.

### US-14: Process asynchronous TopUpNet callbacks safely
**Mapped requirement:** FR-14  |  **Module:** Biller Integration  |  **Priority:** Must

As a TopUpNet biller system, I want to deliver a payment result through the callback URL, so that asynchronous payments are completed or failed exactly once.

**Scenario 1 - First callback**
- **Given** a valid callback references an Unknown or SentToBiller payment and has a new callback identifier
- **When** the callback endpoint processes it
- **Then** the callback is authenticated/validated, the payment is resolved once, and the event is audited.

**Scenario 2 - Duplicate callback**
- **Given** the callback identifier or event was already processed
- **When** the same callback is delivered again
- **Then** the duplicate is ignored, no second ledger movement or notification is created, and the duplicate is logged.

### US-15: Integrate the required billers through separate adapters
**Mapped requirement:** FR-15  |  **Module:** Biller Integration  |  **Priority:** Must

As a PayLink integration service, I want to support the required biller protocols behind a common interface, so that differences in protocol and response behavior do not leak into payment processing.

**Scenario 1 - Required integrations**
- **Given** the deployment includes ElectroCo, AquaCo, and TopUpNet mock billers
- **When** an inquiry/payment is routed to each
- **Then** ElectroCo uses REST/JSON and normally responds in under one second; AquaCo uses SOAP-style XML over HTTP, normally responds in 2-4 seconds, and rejects payments above the bill amount; TopUpNet uses REST, returns an accepted acknowledgement first, then sends a later success/failed callback. Each adapter normalizes outcomes to the common domain result.

**Scenario 2 - NetCo optional batch**
- **Given** NetCo batch support is enabled
- **When** the nightly batch runs
- **Then** payments are exported in CSV and the result file can be imported; NetCo is an optional extension, not a blocker for the three mandatory integrations.

### US-16: Calculate fees and apply promotions
**Mapped requirement:** FR-16  |  **Module:** Fees & Commissions  |  **Priority:** Must

As a customer or agent, I want to see a fee calculated from the selected biller service and current rules, so that the payable total is transparent and consistent.

**Scenario 1 - Fixed fee**
- **Given** the service is electricity or water and no promotion is active
- **When** the fee is calculated
- **Then** the fee is exactly 2.50 EGP.

**Scenario 2 - Percentage and tiered fees**
- **Given** the service is mobile top-up or internet
- **When** the fee is calculated
- **Then** mobile uses 1.5% with a 1 EGP minimum; internet uses 2 EGP up to 200 EGP and 4 EGP above 200 EGP.

**Scenario 3 - Promotion**
- **Given** an active configured promotion applies to the chosen biller within its start/end period
- **When** the fee is calculated
- **Then** the effective service fee is zero for the selected biller during the promotion period.

### US-17: Allow an agent to pay on behalf of a customer
**Mapped requirement:** FR-17  |  **Module:** Fees & Commissions  |  **Priority:** Should

As a PayLink agent, I want to execute a walk-in bill payment using the agent wallet, so that the customer can pay cash at the shop and the agent receives the configured commission.

**Scenario 1 - Agent payment success**
- **Given** the agent is active, the bill is valid, and the agent wallet can cover the payment total
- **When** the agent submits payment for the walk-in customer
- **Then** the agent wallet is the payer wallet, the beneficiary/customer details are retained when supplied, and on Completed the agent wallet receives commission equal to 40% of the actual charged service fee.

**Scenario 2 - No commission on failed/zero-fee payments**
- **Given** the payment fails or the effective service fee is zero
- **When** the payment result is settled
- **Then** no commission is credited for the failed payment; a zero-fee promotion yields zero commission.

### US-18: Enforce single-payment and daily limits
**Mapped requirement:** FR-18  |  **Module:** Fraud Checks  |  **Priority:** Must

As a customer or agent, I want payments to be checked against configured amount and daily limits, so that the system prevents payments outside policy.

**Scenario 1 - Single-payment bounds**
- **Given** a payment amount is below 5 EGP or above 10,000 EGP
- **When** fraud/limit validation runs
- **Then** the payment is rejected with a clear reason and no biller dispatch occurs.

**Scenario 2 - Daily tier limit**
- **Given** the payment would exceed 5,000 EGP for Basic or 30,000 EGP for Verified
- **When** the payment is validated
- **Then** the payment is rejected with the applicable tier limit and remaining quota; the configured policy is applied before hold.

### US-19: Apply the payment velocity rule
**Mapped requirement:** FR-19  |  **Module:** Fraud Checks  |  **Priority:** Should

As a system, I want to detect more than five payment attempts within a rolling 60-second window, so that automated abuse is temporarily blocked.

**Scenario 1 - Velocity threshold**
- **Given** an account has already made five payment attempts in the preceding 60 seconds
- **When** a sixth attempt is received
- **Then** the sixth attempt is rejected and the account is temporarily blocked for 10 minutes; the time window is rolling, not a fixed clock minute.

**Scenario 2 - Block expiry/manual block**
- **Given** a temporary block expires and no manual support block is active
- **When** the account is checked again
- **Then** the temporary block is removed automatically; a manual support block remains until support unblocks it.

### US-20: Search payments by reference and view full history
**Mapped requirement:** FR-20  |  **Module:** Support / Payment Processing  |  **Priority:** Must

As a support employee, I want to locate a payment and inspect its full timeline, so that I can investigate customer questions and stuck payments.

**Scenario 1 - Found payment**
- **Given** a valid payment reference exists
- **When** support searches by reference
- **Then** the system returns payment details, biller details, amount breakdown, current state, state-transition history, retry/callback events, and timestamps.

**Scenario 2 - Unknown reference**
- **Given** no payment matches the reference
- **When** support searches
- **Then** the system returns a not-found response without exposing another customer payment.

### US-21: Block and unblock customer accounts
**Mapped requirement:** FR-21  |  **Module:** Accounts & Wallet  |  **Priority:** Should

As a support employee, I want to manually block or unblock a customer account, so that support can handle account-risk incidents.

**Scenario 1 - Manual block/unblock**
- **Given** support has the required permission and a reason
- **When** support changes account status
- **Then** the account status is updated, the actor/time/reason are audited, and blocked accounts cannot initiate wallet operations.

**Scenario 2 - Differentiate temporary velocity block**
- **Given** an automatic velocity block has an expiry timestamp
- **When** support reviews the account
- **Then** manual support blocking is distinguished from the temporary 10-minute velocity block and cannot be silently cleared by expiry.

### US-22: Notify customers when payments complete or fail
**Mapped requirement:** FR-22  |  **Module:** Notifications  |  **Priority:** Must

As a customer, I want to receive SMS and push messages for terminal payment outcomes, so that I know whether the bill was paid or the funds were returned.

**Scenario 1 - Completion/failure notification**
- **Given** a payment reaches Completed or Refunded after confirmed failure
- **When** the notification event is emitted
- **Then** SMS and push notifications are queued with a clear result, reference, and amount; email may be supported as an additional channel.

**Scenario 2 - Provider outage**
- **Given** the notification provider is unavailable
- **When** the payment completes or fails
- **Then** the payment result is not rolled back or blocked by the notification outage; delivery is retried separately.

### US-23: Retry failed notifications
**Mapped requirement:** FR-23  |  **Module:** Notifications  |  **Priority:** Should

As a system, I want failed messages to be retried automatically, so that temporary provider outages do not permanently suppress receipts.

**Scenario 1 - Retry exhausted**
- **Given** a notification delivery attempt fails
- **When** the retry worker processes the message
- **Then** the system performs up to three retries after the initial attempt and then marks the notification UNDELIVERED with the final error and attempt count.

**Scenario 2 - Successful retry**
- **Given** a retry attempt succeeds
- **When** the provider confirms delivery
- **Then** the notification is marked SENT and no further retry is scheduled.

### US-24: Update fees and limits without redeployment
**Mapped requirement:** FR-24  |  **Module:** Configuration  |  **Priority:** Should

As a system administrator, I want to change fee and limit settings at runtime, so that business rules can be updated without rebuilding or redeploying the application.

**Scenario 1 - Runtime configuration update**
- **Given** an authorized admin changes a valid fee/limit value
- **When** the setting is saved
- **Then** new inquiries use the new effective configuration without redeployment, and the action is audited.

**Scenario 2 - Preserve existing transaction snapshot**
- **Given** an inquiry/payment already captured a fee/limit calculation
- **When** a configuration value changes
- **Then** the historical transaction values remain unchanged; new configuration applies to subsequent eligible inquiries/payments.

### US-25: Record immutable audit entries
**Mapped requirement:** FR-25  |  **Module:** Cross-Cutting Audit  |  **Priority:** Must

As a auditor / operations user, I want all money movements and privileged actions to be traceable, so that the team can prove who did what, when, and why.

**Scenario 1 - Financial/admin audit**
- **Given** a top-up, hold, capture, release, refund, fee/commission movement, or admin/support action occurs
- **When** the operation commits
- **Then** an immutable audit record is written with actor, role, action, entity reference, UTC timestamp, and reason/context.

**Scenario 2 - Atomicity**
- **Given** a financial mutation fails before commit
- **When** the transaction rolls back
- **Then** neither a partial ledger movement nor a misleading success audit record is committed.

### US-26: Run nightly settlement reconciliation
**Mapped requirement:** FR-26  |  **Module:** Reconciliation  |  **Priority:** Should

As a system scheduler / support employee, I want PayLink records to be compared with biller settlement data, so that missing, extra, or mismatched payments are detected.

**Scenario 1 - Generate report**
- **Given** a settlement file for a biller and settlement date is received
- **When** the nightly reconciliation job runs
- **Then** records are matched by stable payment/biller reference and amount/status, and a report lists matched items and all discrepancies.

**Scenario 2 - Flag mismatch**
- **Given** a settlement file contains an unknown, missing, or amount/status-mismatched payment
- **When** the comparison completes
- **Then** the discrepancy is retained for support review and does not automatically refund an Unknown payment without definitive evidence.

### US-27: Request a refund for a completed payment
**Mapped requirement:** FR-27  |  **Module:** Payment Processing  |  **Priority:** Could

As a customer and support employee, I want to submit a refund request for a completed payment and have it reviewed, so that a valid post-completion refund can be handled with financial traceability.

**Scenario 1 - Request and approval**
- **Given** the payment is Completed and no prior approved refund exceeds the captured amount
- **When** the customer submits a reason and support approves the request
- **Then** a separate RefundRequest is approved and a compensating credit ledger entry is posted; the Payment remains Completed.

**Scenario 2 - Rejection/duplicate protection**
- **Given** the request is invalid, already fully refunded, or support rejects it
- **When** the request is reviewed
- **Then** no compensating credit is posted, the reason is retained, and the Payment state remains unchanged.

### US-28: View daily operational and financial totals
**Mapped requirement:** FR-28  |  **Module:** Reporting / Admin  |  **Priority:** Could

As a system administrator / finance user, I want to view daily payment, fee, commission, and biller failure totals, so that I can monitor operations and revenue.

**Scenario 1 - Daily summary**
- **Given** the requested business date has recorded payments
- **When** an authorized user opens the daily totals report
- **Then** the report shows payment counts/amounts, service-fee income, agent commissions, and failures grouped by biller.

**Scenario 2 - Consistent totals**
- **Given** payments are concurrently completing or being reconciled
- **When** the report is generated for a closed reporting window
- **Then** the report uses a defined Africa/Cairo business date while stored event timestamps remain UTC, and totals can be traced to source records.

## 7. Non-Functional Requirements
| ID | Quality | Measurable target | Verification |
|---|---|---|---|
| NFR-1 | Correctness | Zero double charges and zero negative wallet balances under duplicate/idempotent and concurrent requests; zero floating-point money calculations. | Automated duplicate, callback, concurrency, and ledger-invariant tests. |
| NFR-2 | Performance | Sustain 100 payments per second for 60 seconds (6,000 payments) against mock billers. | Load test against the Docker Compose environment. |
| NFR-3 | Resilience | A biller outage must not stop payments to other billers; live biller calls time out at 10 seconds and become Unknown; notification outage must not roll back a payment. | Fault-injection tests including a 12-second biller delay and notification provider outage. |
| NFR-4 | Modifiability | Adding a biller changes only the Biller Integration module and configuration; the ElectroCo v2 change does not modify other modules; fee/limit changes require no redeployment. | Review changed-file diff and runtime configuration update test. |
| NFR-5 | Auditability | 100% of money movements and admin/support actions have immutable actor, time, action, and reason records. | Integration tests compare financial/admin mutations with audit entries. |
| NFR-6 | Testability | At least 70% line coverage on domain logic, measured in CI; all eight hard cases have automated tests. | GitHub Actions coverage report and hard-case test suite. |
| NFR-7 | Data integrity and lifecycle safety | Wallet available/held values always equal ledger-derived sums; no illegal state transition is persisted. | Ledger invariant tests, forbidden-transition tests, DB constraints, and reconciliation tests. |

## 8. Hard-Case Test Traceability


| # | Hard Case | Traceability | Expected Outcome |
|---:|---|---|---|
| **1** | Duplicate payment request / slow network retry | US-10; NFR-1 | Same key and same payload returns the original result; no second payment or ledger debit. |
| **2** | ElectroCo responds after 12 seconds | US-12, US-13; NFR-3, NFR-7 | After the 10-second live timeout, status is **Unknown** and the hold remains; later resolution follows retry/callback/reconciliation. |
| **3** | AquaCo returns a refusal/error code | US-12, US-15, US-22; NFR-3 | Payment reaches **Failed** then **Refunded**, hold is released through ledger, and customer receives a clear failure notice. |
| **4** | Two simultaneous payments exceed available funds | US-05, US-12; NFR-1, NFR-7 | Wallet row lock serializes holds; only one succeeds and the balance never becomes negative. |
| **5** | SMS provider is unavailable at payment completion | US-22, US-23; NFR-3 | Payment completion is unaffected; notification retries independently and becomes **Undelivered** after the allowed retries. |
| **6** | TopUpNet sends the same success callback twice | US-14; NFR-1 | Callback deduplication processes the result once; duplicate is ignored and logged. |
| **7** | Settlement file contradicts a local Failed status | US-26; NFR-7 | Reconciliation stores and flags the discrepancy for support; it does not silently rewrite the payment or auto-refund an uncertain result. |
| **8** | A new biller is onboarded | US-15; NFR-4 | Only a new adapter/integration and configuration are added; existing modules remain unchanged. |

---

## 9. Ambiguities, Questions, and Team Decisions

| # | Ambiguity | Decision |
|---:|---|---|
| **1** | Does the daily limit count bill amount or bill plus fee, and do pending payments reserve quota? | Count total debited (**bill + fee**) across `FundsHeld`, `SentToBiller`, `Unknown`, and `Completed`; release quota when the payment is `Failed`/`Refunded`. |
| **2** | How can FR-27 refund a Completed payment if Completed is final? | Keep `Completed` final. Model FR-27 as a separate `RefundRequest` and compensating ledger credit; `Payment.status` remains `Completed`. |
| **3** | Which wallet pays for an agent-assisted walk-in payment? | Team decision: the **agent wallet** is the payer wallet; the walk-in customer is retained as beneficiary/reference where provided. Agent receives **40% of actual service fee** on `Completed` only. The Brief does not define a numeric agent-wallet daily limit; keep this configurable and confirm with the team. |
| **4** | What if an idempotency key is reused with a different request? | Store a request hash with `(payer wallet/account, key)`. Same hash returns the original result; different hash returns **HTTP 409**. |
| **5** | How is the velocity time window measured? | Use a rolling **60-second window**. The sixth attempt triggers rejection and a **10-minute temporary block**; expiry is automatic unless a separate manual support block exists. |
| **6** | What commission applies during a 0-fee promotion? | Commission is **40% of the actual charged fee**; therefore commission is zero when the service fee is zero. |
| **7** | Which timezone defines daily limits and settlement cutoffs? | Persist timestamps in **UTC**; calculate PayLink business-day windows in **Africa/Cairo**. |
| **8** | How are simultaneous wallet holds serialized? | Use a database transaction and **pessimistic row lock** on the wallet while checking funds and appending hold ledger entries. |
## 10. Technical and Architecture Constraints
- Declare and freeze the implementation framework in Phase 1. Current team implementation baseline: **Python FastAPI with PostgreSQL**.
- Use a relational database with at least 10 tables and repository-managed schema migrations.
- Expose at least 20 REST endpoints and document them with OpenAPI.
- Include an asynchronous flow: TopUpNet callback / in-process event flow in Phase 1, with broker evolution planned for Phase 2.
- Use at least five design patterns for justified reasons. Suitable choices include Adapter and Factory (billers), Strategy (fees), State (payment), Chain of Responsibility (fraud checks), Observer (notifications), and Command (retries).
- Use a layered or hexagonal modular monolith for Phase 1. Phase 2 evolves Notifications and Reconciliation toward event-driven or service-based communication and records the choice in ADRs.
- Provide Dockerfiles, docker compose for the app/database/mock billers, and GitHub Actions to build, lint, test, report coverage, and build images.
- Include unit tests, API/database integration tests, and one automated test for each of the eight hard cases in Student Brief Section 2.7.

## 11. Design Pack Index
The PlantUML source files in `docs/design/` are the authoritative editable diagrams:
- `use-case-diagram.puml` - Use cases and actors for customer, agent, support, admin, billers, scheduler, and notification provider.
- `domain-class-diagram.puml` - Corrected domain model: wallets and ledger, billers and services, fees, payment lifecycle history, callbacks, notifications, refund requests, audit, and reconciliation.
- `payment-sequence.puml` - Bill payment with idempotency, fraud checks, hold, biller dispatch, success/failure/Unknown, retries, and notifications.
- `failed-payment-refund-sequence.puml` - Confirmed biller failure: Failed, release hold, then Refunded.
- `payment-state-diagram.puml` - Exact state transitions from Student Brief Section 2.5.
- `database-erd.puml` - Relational schema proposal with more than 10 tables, including ledger, callbacks, refund requests, notifications, audit, and reconciliation.

### Design invariants
1. Wallet available/held balances are derived from append-only ledger deltas; the schema must not allow direct balance overwrites.
2. Every payment has exactly one payer wallet and one biller service. Agent payments use the agent wallet as payer under the adopted team decision.
3. A biller timeout produces Unknown and leaves funds held. Only a definitive failure permits the Failed -> Refunded hold-release path.
4. Completed remains a final Payment state. A refund of a completed payment is separate from payment lifecycle and posts a compensating ledger credit only after support approval.
5. Idempotency uniqueness is scoped to payer wallet/account and key; request_hash detects key reuse with a changed payload.
6. Money values use exact DECIMAL types. Store timestamps in UTC; evaluate business dates in Africa/Cairo.

