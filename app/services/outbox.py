from sqlalchemy.orm import Session

from app.models import OutboxEvent


def enqueue_event(db: Session, event_type: str, payload: dict) -> OutboxEvent:
    event = OutboxEvent(event_type=event_type, payload=payload)
    db.add(event)
    db.flush()
    return event
