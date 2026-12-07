"""Sending email over SMTP (any provider: Gmail, SendGrid, Mailgun, Amazon SES, Resend...).

Without SMTP_HOST, development prints emails to the log so you can click the
links locally. Production never logs email bodies (they contain reset links).
"""

import logging
import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def send_email(to: str, subject: str, body: str) -> None:
    """Send a plain-text email. Errors are logged, not raised: this runs as a background task."""
    settings = get_settings()
    if not settings.smtp_host:
        if settings.is_production:
            logger.error("SMTP_HOST is not configured; email to %s was NOT sent", to)
        else:
            logger.warning(
                "SMTP not configured. Email that would be sent:\nTo: %s\nSubject: %s\n\n%s", to, subject, body
            )
        return

    message = EmailMessage()
    message["From"] = settings.email_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)

    context = ssl.create_default_context()
    try:
        if settings.smtp_port == 465:  # implicit TLS
            server: smtplib.SMTP = smtplib.SMTP_SSL(settings.smtp_host, 465, timeout=15, context=context)
        else:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
        with server:
            if settings.smtp_starttls and settings.smtp_port != 465:
                server.starttls(context=context)
            if settings.smtp_username and settings.smtp_password:
                server.login(settings.smtp_username, settings.smtp_password.get_secret_value())
            server.send_message(message)
        logger.info("Sent email '%s' to %s", subject, to)
    except (OSError, smtplib.SMTPException):
        logger.exception("Failed to send email '%s' to %s", subject, to)
