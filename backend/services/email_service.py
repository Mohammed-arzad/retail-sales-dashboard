"""Password-reset e-mail. Uses SMTP when configured, otherwise logs the link (development)."""
import logging
import smtplib
from email.message import EmailMessage

from ..config import get_settings

log = logging.getLogger("arzadzz.email")
settings = get_settings()


def send_password_reset(to_email: str, token: str) -> None:
    link = f"{settings.frontend_url}/?reset_token={token}"
    if not settings.smtp_host:
        # No SMTP configured: never log in production, only in development.
        if not settings.is_production:
            log.warning("PASSWORD RESET for %s -> %s", to_email, link)
        return
    msg = EmailMessage()
    msg["Subject"] = "Reset your Arzadzz password"
    msg["From"] = settings.smtp_from
    msg["To"] = to_email
    msg.set_content(f"We received a request to reset your password.\n\nOpen this link within "
                    f"{settings.reset_token_expire_minutes} minutes:\n{link}\n\nIf this wasn't you, ignore this e-mail.")
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            smtp.starttls()
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password or "")
            smtp.send_message(msg)
    except Exception:  # never reveal mail failures to the caller (prevents account enumeration)
        log.exception("Could not send reset e-mail")
