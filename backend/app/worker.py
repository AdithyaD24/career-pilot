"""Background worker: syncs mailboxes and sends follow-up reminders on a schedule.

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
from app.services import mail, rate_limit, reminders

logger = logging.getLogger("app.worker")


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())

    for provider, module in mail.PROVIDERS.items():
        if not module.is_configured():
            logger.info("%s sync is not configured", provider.value)
    interval = settings.mail_sync_interval_minutes * 60
    logger.info("Worker started: runs every %s minutes", settings.mail_sync_interval_minutes)
    while not stop.is_set():
        try:
            processed = mail.sync_all(SessionLocal)
            logger.info("Mail sync done: %s new messages", processed)
        except Exception:
            logger.exception("Mail sync round failed")  # keep the worker alive
        if settings.follow_up_reminders_enabled:
            try:
                sent = reminders.send_due_reminders(SessionLocal)
                if sent:
                    logger.info("Sent %s follow-up reminder emails", sent)
            except Exception:
                logger.exception("Follow-up reminder round failed")
        try:
            with SessionLocal() as db:
                rate_limit.prune(db)
        except Exception:
            logger.exception("Rate limit cleanup failed")
        stop.wait(interval)
    logger.info("Worker stopped")


if __name__ == "__main__":
    main()
