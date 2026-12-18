# ADR-002: Synchronous Use-Case Calls and Asynchronous Outbox Events

- Status: Accepted
- Date: 2026-12-10
- Decision owners: PayLink team (confirm actual named owners before submission)

## Context
Payment authorization, wallet hold/capture/release, and idempotency must be consistent. Notifications and reconciliation are allowed to complete asynchronously and must not block a payment when an external provider is unavailable.

## Options

| Option | Benefits | Costs / risks |
|---|---|---|
| Direct synchronous calls between every module | Easy to follow; immediate result | Notification downtime could affect payment response; tight coupling; multi-module call chains |
| In-process domain events only | Low infrastructure overhead | Events are lost on process crash unless persisted; does not meet the Phase 2 broker evolution on its own |
| Transactional outbox + RabbitMQ workers | Persist event with business transaction; workers independently retry; broker buffers load | More moving parts; requires outbox publisher, idempotent consumers, and operational monitoring |

## Decision
Use direct application-service calls inside the core transaction for required payment work. Write asynchronous work into `outbox_events` in the same database transaction. A publisher sends durable messages to RabbitMQ. Notifications and Reconciliation workers consume distinct queues and use a `processed_events` idempotency table.

## Delivery semantics
RabbitMQ is treated as **at-least-once**. Consumers must be idempotent. The system does not claim exactly-once message delivery. Notification retries are initial attempt plus three retries (four attempts total), then `UNDELIVERED`.

## Consequences
- A provider outage does not roll back `Payment.status` or ledger entries.
- Outbox publisher and workers can be restarted without losing committed work.
- Duplicate event delivery is expected and handled using event IDs.
- Poison messages and dead-letter policy should be added before production.
