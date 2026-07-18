"""Notification layer for the daily auto-run (Phase 3 of the unattended
operation build). Sends a best-effort summary after every run, trying
providers in priority order (Telegram, Email, WhatsApp) and stopping at
the first success. A provider with absent/placeholder credentials is
logged and skipped -- never treated as an error. No provider raising or
failing is ever allowed to fail the daily run itself; see notify_all()'s
docstring.

Reuses existing, already-tested business logic rather than duplicating
it: TelegramNotifier wraps auto_alert.send_telegram() (same Telegram Bot
API call, same credential guard) instead of reimplementing it.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import smtplib
from email.mime.text import MIMEText
from typing import List, Optional

from auto_alert import send_telegram
from config.settings import EMAIL_CONFIG, validate_credentials
from src.utils.logger import get_logger

logger = get_logger("notifications")


class NotificationProvider:
    """Base interface every notifier implements. send() must never raise
    out of a well-behaved implementation -- notify_all() also wraps each
    call defensively so a provider bug can't take down the daily run that
    triggered it."""
    name = "base"

    def send(self, message: str) -> bool:
        raise NotImplementedError


class TelegramNotifier(NotificationProvider):
    """Thin wrapper around the existing auto_alert.send_telegram() --
    reuses that function's Telegram Bot API call and its
    validate_credentials(require=["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"])
    guard directly, rather than duplicating either."""
    name = "telegram"

    def send(self, message: str) -> bool:
        return send_telegram(message)


class EmailNotifier(NotificationProvider):
    """SMTP fallback. Gated on EMAIL_CONFIG via the same
    validate_credentials() guard pattern auto_alert.send_telegram() uses,
    so an unconfigured mail server is skipped and logged, not an error."""
    name = "email"

    def send(self, message: str) -> bool:
        problems = validate_credentials(
            require=["SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "EMAIL_FROM", "EMAIL_TO"]
        )
        if problems:
            for p in problems:
                logger.info(f"Email notifier skipped: {p}")
            return False
        try:
            msg = MIMEText(message)
            msg["Subject"] = "Swing Trading System - Daily Run Summary"
            msg["From"] = EMAIL_CONFIG["from_addr"]
            msg["To"] = EMAIL_CONFIG["to_addr"]
            with smtplib.SMTP(EMAIL_CONFIG["smtp_host"], int(EMAIL_CONFIG["smtp_port"]), timeout=30) as server:
                server.starttls()
                server.login(EMAIL_CONFIG["smtp_user"], EMAIL_CONFIG["smtp_password"])
                server.sendmail(EMAIL_CONFIG["from_addr"], [EMAIL_CONFIG["to_addr"]], msg.as_string())
            logger.info("Email notification sent successfully")
            return True
        except Exception as e:
            logger.error(f"Email notification error: {e}")
            return False


class WhatsAppNotifier(NotificationProvider):
    """Explicit future placeholder. The spec lists WhatsApp as priority 3
    "(future)" -- no WhatsApp Business API credentials or integration
    exist in this project. send() always returns False so notify_all()
    logs and moves on, the same as any other unconfigured provider,
    rather than silently doing nothing or raising NotImplementedError."""
    name = "whatsapp"

    def send(self, message: str) -> bool:
        logger.info("WhatsApp notifier is not implemented yet (future work) -- skipping")
        return False


def notify_all(message: str, providers: Optional[List[NotificationProvider]] = None) -> dict:
    """Try each provider in priority order and stop at the first success.

    providers: optional injected list, for testing without hitting any
    real network endpoint -- the same dependency-injection pattern
    DataIngestion(live_provider=...) and daily_auto_run(live_provider=...)
    already use elsewhere in this project. Defaults to the real priority
    order: Telegram, then Email, then WhatsApp.

    Never raises: each provider's send() is called inside its own
    try/except, so one provider's unexpected exception is logged and
    treated as a failed attempt, not propagated -- callers (daily_auto_run)
    can therefore call this unconditionally without their own try/except.

    Returns {"attempted": {provider_name: True/False, ...}, "sent_via":
    name_or_None} describing exactly what was tried and what (if
    anything) worked, so callers can report it without re-deriving it.
    """
    if providers is None:
        providers = [TelegramNotifier(), EmailNotifier(), WhatsAppNotifier()]

    results = {}
    sent_via = None
    for provider in providers:
        try:
            ok = bool(provider.send(message))
        except Exception as e:
            logger.error(f"Notifier '{provider.name}' raised unexpectedly: {e}")
            ok = False
        results[provider.name] = ok
        if ok:
            sent_via = provider.name
            break  # stop at first success -- lower-priority channels not needed

    if sent_via is None:
        logger.warning("Notification: no provider succeeded or was configured -- continuing normally")

    return {"attempted": results, "sent_via": sent_via}
