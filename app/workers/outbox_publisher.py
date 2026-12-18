from __future__ import annotations

import json
import time
from datetime import datetime, timezone

from sqlalchemy import select

from app.database import SessionLocal
from app.models import OutboxEvent


def route_for_event(event_type: str) -> str:
    if event_type.startswith("payment."):
        return "paylink.notifications"
    if event_type.startswith("reconciliation."):
        return "paylink.reconciliation"
    raise ValueError(f"No queue mapping for event type {event_type}")


def publish_batch(connection, limit: int = 100) -> int:
    import pika

    channel = connection.channel()
    channel.confirm_delivery()
    channel.queue_declare(queue="paylink.notifications", durable=True)
    channel.queue_declare(queue="paylink.reconciliation", durable=True)
    published = 0
    with SessionLocal() as db:
        events = db.scalars(select(OutboxEvent).where(OutboxEvent.published_at.is_(None)).order_by(OutboxEvent.created_at).limit(limit)).all()
        for event in events:
            try:
                queue = route_for_event(event.event_type)
                confirmed = channel.basic_publish(
                    exchange="",
                    routing_key=queue,
                    body=json.dumps({"event_id": event.id, "event_type": event.event_type, "payload": event.payload}),
                    properties=pika.BasicProperties(delivery_mode=2, content_type="application/json"),
                    mandatory=True,
                )
                if confirmed is False:
                    raise RuntimeError("RabbitMQ did not confirm event publication")
                event.published_at = datetime.now(timezone.utc)
                event.attempts += 1
                published += 1
            except Exception as exc:
                event.attempts += 1
                event.last_error = f"{type(exc).__name__}: {exc}"
        db.commit()
    return published


def run_forever(rabbitmq_url: str):
    import pika

    while True:
        try:
            connection = pika.BlockingConnection(pika.URLParameters(rabbitmq_url))
            try:
                publish_batch(connection)
            finally:
                connection.close()
        except Exception:
            pass
        time.sleep(2)
