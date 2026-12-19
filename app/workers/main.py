import os
import time

from app.config import settings
from app.database import SessionLocal
from app.services.retry import retry_due_unknown_payments
from app.workers.consumer import consume_forever
from app.workers.outbox_publisher import run_forever


def run_retry_worker():
    while True:
        try:
            with SessionLocal() as db:
                retry_due_unknown_payments(db)
        except Exception:
            pass
        time.sleep(10)


if __name__ == "__main__":
    role = os.getenv("WORKER_ROLE", "notifications")
    if role == "publisher":
        run_forever(settings.rabbitmq_url)
    elif role == "retry":
        run_retry_worker()
    else:
        consume_forever(role)
