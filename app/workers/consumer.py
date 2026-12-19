from __future__ import annotations

import json
import time

from app.config import settings
from app.database import SessionLocal
from app.workers.handlers import handle_payment_notification, handle_reconciliation_event


def consume_forever(role: str):
    import pika

    queue = "paylink.notifications" if role == "notifications" else "paylink.reconciliation"
    while True:
        try:
            connection = pika.BlockingConnection(pika.URLParameters(settings.rabbitmq_url))
            channel = connection.channel()
            channel.queue_declare(queue=queue, durable=True)
            channel.basic_qos(prefetch_count=10)

            def callback(ch, method, properties, body):
                try:
                    event = json.loads(body.decode("utf-8"))
                    with SessionLocal() as db:
                        if role == "notifications":
                            handle_payment_notification(db, event["payload"], event_id=event["event_id"])
                        else:
                            handle_reconciliation_event(db, event["payload"], event_id=event["event_id"])
                    ch.basic_ack(delivery_tag=method.delivery_tag)
                except Exception:
                    ch.basic_nack(delivery_tag=method.delivery_tag, requeue=True)

            channel.basic_consume(queue=queue, on_message_callback=callback)
            channel.start_consuming()
        except Exception:
            time.sleep(3)
