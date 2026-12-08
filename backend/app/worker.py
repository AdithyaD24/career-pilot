"""Background worker: syncs Gmail accounts and sends follow-up reminders on a schedule.

Run it next to the API:  python -m app.worker
(docker compose runs it as the `worker` service.)

It is a separate process so the API stays fast and only one place does
periodic work, however many API replicas you run.
"""

import logging
import signal
import threading

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import SessionLocal
from app.services import gmail, reminders

logger = logging.getLogger("app.worker")


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())

    if not gmail.is_configured():
        logger.warning("GOOGLE_CLIENT_ID/GOOGLE_CLIENT_SECRET not set: Gmail sync is off")
    interval = settings.gmail_sync_interval_minutes * 60
    logger.info("Worker started: runs every %s minutes", settings.gmail_sync_interval_minutes)
    while not stop.is_set():
        if gmail.is_configured():
            try:
                processed = gmail.sync_all(SessionLocal)
                logger.info("Gmail sync done: %s new messages", processed)
            except Exception:
                logger.exception("Gmail sync round failed")  # keep the worker alive
        if settings.follow_up_reminders_enabled:
            try:
                sent = reminders.send_due_reminders(SessionLocal)
                if sent:
                    logger.info("Sent %s follow-up reminder emails", sent)
            except Exception:
                logger.exception("Follow-up reminder round failed")
        stop.wait(interval)
    logger.info("Worker stopped")


if __name__ == "__main__":
    main()
