# PayLink Phase 2 - Design Pattern Catalogue

The “before” fragments below are **illustrative anti-patterns**, not a claim that these exact lines existed in a prior committed version. The Phase 1 repository was a skeleton and did not contain the full business implementation. The implementation and mapping below show where each final pattern is used.

## 1. Adapter - isolate biller protocols

- Problem: ElectroCo uses signed REST/JSON v2 with piasters; AquaCo uses SOAP-style XML; TopUpNet returns accepted and later calls back.
- Illustrative before:

```python
if biller_code == "ELECTROCO":
    # build ElectroCo-specific JSON and call HTTP
    ...
elif biller_code == "AQUACO":
    # build SOAP XML and parse XML
    ...
elif biller_code == "TOPUPNET":
    # accepted + callback logic
    ...
```

- Prompt used: “Create a common BillerAdapter interface with inquire, pay, and lookup methods. Hide REST/JSON, SOAP/XML, and async callback behavior inside separate adapters. Payment orchestration must receive normalized results and must not branch on provider protocol.”
- AI output: `BillerAdapter`, `ElectroCoV2Adapter`, `AquaCoAdapter`, `TopUpNetAdapter` implement a common contract.
- Critique/fix: a generic adapter that leaked raw provider dictionaries would still couple Payment Processing to provider fields. The final code normalizes outcomes to `InquiryResult`/`PaymentResult`; provider response conversion remains in integration files.
- Final code: `app/integrations/base.py`, `electroco_v2.py`, `aquaco.py`, `topupnet.py`.

## 2. Factory - select adapter by configuration

- Problem: application services should not instantiate provider clients with hard-coded `if/elif` branches.
- Illustrative before:

```python
adapter = ElectroCoV2Adapter() if code == "ELECTROCO" else AquaCoAdapter()
```

- Prompt used: “Implement a registry-based adapter factory keyed by the Biller Catalog adapter_key. Fail fast when an unknown adapter is requested; allow a new adapter to be registered without changing payment orchestration.”
- AI output: `BillerAdapterFactory.register()` and `.create()` map keys to adapter classes.
- Critique/fix: auto-discovery by importing every module could hide startup errors. The final implementation uses explicit registration so enabled adapters are visible and testable.
- Final code: `app/integrations/factory.py`; adapter registration is performed during application startup.

## 3. Strategy - fee calculation

- Problem: fixed, percentage, tiered, and promotional fee rules must be added without a growing conditional in payment code.
- Illustrative before:

```python
if service == "ELECTRICITY":
    fee = Decimal("2.50")
elif service == "MOBILE":
    fee = max(amount * Decimal("0.015"), Decimal("1.00"))
```

- Prompt used: “Create one fee strategy per fee type. Use Decimal only, apply minimum fees, tier thresholds, and active zero-fee promotions. Keep money rounding deterministic to two decimal places.”
- AI output: strategy implementations for fixed, percentage, and tiered fees, plus promotion override.
- Critique/fix: floating-point arithmetic and deriving a fee from a biller name would be unsafe. The final code uses Decimal and reads the selected FeeRule/configuration.
- Final code: `app/domain/fees.py`, `app/services/catalog.py`.

## 4. State - payment lifecycle

- Problem: invalid transitions such as `Completed -> Refunded` must be impossible; unknown outcomes cannot release held money.
- Illustrative before:

```python
payment.status = "COMPLETED"  # arbitrary direct assignment
```

- Prompt used: “Implement a Payment State Machine that permits only Student Brief Section 2.5 transitions. Completed, Rejected, and Refunded are final. Unknown can only move to Completed or Failed.”
- AI output: central transition table with validation and status history.
- Critique/fix: an initial idea to change `Completed` to `Refunded` would contradict the final-state rule. Final refunds of completed payments use a separate `RefundRequest` and compensating ledger credit; Payment stays Completed.
- Final code: `app/domain/payment_state.py`, `app/services/payments.py`, `app/services/refunds.py`, `payment_status_history` table.

## 5. Chain of Responsibility - fraud checks

- Problem: account block, payment amount bounds, daily limits, and velocity checks should be independently testable and ordered.
- Illustrative before:

```python
if account.blocked:
    reject()
if amount > limit:
    reject()
if too_many_requests:
    reject()
```

- Prompt used: “Implement fraud checks as composable rules returning a rejection reason or passing control to the next rule. Preserve the 5–10,000 EGP single-payment bounds, basic/verified daily limits, and rolling 60-second velocity rule.”
- AI output: linked rule chain for account, amount, daily limit, and velocity checks.
- Critique/fix: counting completed payments only would allow concurrent in-flight payments to bypass the cap. Final rule reserves bill + fee across FundsHeld/SentToBiller/Unknown/Completed and releases failed/refunded quota.
- Final code: `app/domain/fraud.py`, invoked from `app/services/payments.py`.

## Additional pattern - Transactional Outbox / Observer-style event handling

Payment state changes create events in the same DB transaction. A separate publisher sends them to RabbitMQ; notification and reconciliation workers observe those events. This prevents notification provider downtime from rolling back the payment. Final code: `app/services/outbox.py`, `app/workers/outbox_publisher.py`, `app/workers/handlers.py`.

## Pattern-to-folder mapping

| Pattern | Folder / file |
|---|---|
| Adapter | `app/integrations/` |
| Factory | `app/integrations/factory.py` |
| Strategy | `app/domain/fees.py` |
| State | `app/domain/payment_state.py` |
| Chain of Responsibility | `app/domain/fraud.py` |
| Observer-style event handling + Outbox | `app/services/outbox.py`, `app/workers/` |

The Student Brief asks for five different patterns. Adapter, Factory, Strategy, State, and Chain of Responsibility are the five primary patterns. The event/outbox implementation is an additional architectural pattern.
