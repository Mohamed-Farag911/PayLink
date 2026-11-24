# Member 4 — User Stories and Acceptance Criteria

**Project:** PayLink  
**Framework:** Python FastAPI  
**Database:** PostgreSQL  
**Author:** Member 4 (replace with the actual team member name)

These six stories are written to contribute to the team's minimum of 25 Phase 1 stories. The FR IDs preserve traceability to Section 3.2 of the Student Brief. Member 1 should merge them into `/docs/requirements.md` and check for duplicate coverage across members.

## M4-US-01 — Enforce the allowed payment state transitions

**Related requirement:** FR-11  
**Priority:** Must

As the payment-processing system, I want every payment to follow only the defined lifecycle transitions, so that an invalid payment state cannot be created.

**Acceptance criteria**

- **Given** a payment is `Initiated`, **When** fraud checks pass and the wallet has sufficient funds, **Then** the payment changes to `FundsHeld`.
- **Given** a payment is `Initiated`, **When** fraud checks fail or the wallet has insufficient funds, **Then** the payment changes to `Rejected`.
- **Given** a payment is in any state, **When** an event attempts a transition not listed in the approved lifecycle, **Then** the transition is rejected and the current state remains unchanged.

## M4-US-02 — Hold funds before sending a biller request

**Related requirement:** FR-12  
**Priority:** Must

As a customer, I want the total payment amount to be held before PayLink contacts the biller, so that the wallet cannot spend the same funds twice.

**Acceptance criteria**

- **Given** a valid payment has passed fraud checks and has sufficient available funds, **When** processing starts, **Then** the payment amount including the service fee is moved from available balance to held balance before the biller request is sent.
- **Given** the biller refuses the payment, **When** PayLink confirms the payment failed, **Then** the hold is released and the payment can move from `Failed` to `Refunded`.
- **Given** the payment is still `Unknown`, **When** no final biller outcome is known, **Then** the held funds are not released automatically.

## M4-US-03 — Handle a biller timeout safely

**Related requirement:** FR-13  
**Priority:** Must

As a customer, I want PayLink to show that a timed-out payment is still being processed, so that I am not incorrectly told it failed or refunded.

**Acceptance criteria**

- **Given** a live biller request has been sent, **When** no answer is received within 10 seconds, **Then** the payment changes to `Unknown`.
- **Given** a payment is `Unknown`, **When** the retry schedule is due, **Then** PayLink re-queries after 1, 5, and 15 minutes, for up to three retries.
- **Given** a payment remains `Unknown`, **When** the outcome is not yet confirmed, **Then** the held money remains held and no automatic refund is issued.

## M4-US-04 — Ignore duplicate asynchronous biller callbacks

**Related requirement:** FR-14  
**Priority:** Must

As the payment-processing system, I want duplicate TopUpNet callbacks to be ignored, so that one biller payment cannot complete or credit the wallet more than once.

**Acceptance criteria**

- **Given** a TopUpNet callback successfully completed a payment once, **When** the same callback is received again, **Then** the duplicate callback is ignored.
- **Given** a duplicate callback is received, **When** it is processed, **Then** no second ledger entry, wallet credit, fee credit, or commission credit is created.
- **Given** a duplicate callback is ignored, **When** callback handling finishes, **Then** the duplicate event is recorded in the system log.

## M4-US-05 — Reject payments that exceed configured limits

**Related requirement:** FR-18  
**Priority:** Must

As a customer, I want PayLink to reject a payment that exceeds the permitted single-payment or daily limit, so that I receive a clear reason and my wallet is not charged.

**Acceptance criteria**

- **Given** a payment amount is below 5 EGP or above 10,000 EGP, **When** the customer submits it, **Then** the payment is rejected with a clear reason and no funds are held.
- **Given** a basic account has reached its 5,000 EGP daily limit, **When** it submits another payment that would exceed that limit, **Then** the payment is rejected and no funds are held.
- **Given** a verified account has reached its 30,000 EGP daily limit, **When** it submits another payment that would exceed that limit, **Then** the payment is rejected and no funds are held.

## M4-US-06 — Audit every money movement and admin action

**Related requirement:** FR-25  
**Priority:** Must

As a support or audit user, I want every money movement and administrative action to be recorded, so that PayLink can trace who did what, when, and why.

**Acceptance criteria**

- **Given** a wallet balance changes, **When** the transaction is committed, **Then** an audit record is created with the actor, timestamp, action, and reason/reference.
- **Given** an administrator changes a biller, fee, limit, or account status, **When** the change is saved, **Then** the action is recorded in the audit log.
- **Given** an audit record cannot be written, **When** a money movement is being committed, **Then** the system must not silently report the operation as successfully audited; the transaction must fail safely or be handled according to the agreed transaction design.

## Traceability summary

| Story | Student Brief requirement | Priority |
|---|---|---|
| M4-US-01 | FR-11 — Payment lifecycle | Must |
| M4-US-02 | FR-12 — Hold/release funds | Must |
| M4-US-03 | FR-13 — Unknown and retries | Must |
| M4-US-04 | FR-14 — Asynchronous callbacks and duplicates | Must |
| M4-US-05 | FR-18 — Single and daily limits | Must |
| M4-US-06 | FR-25 — Audit log | Must |

**Review note:** The final acceptance criteria must be checked against the diagrams and the team's unified requirements document. In particular, `Unknown` must not transition directly to `Refunded`.
