"""Notifications to Slack (incoming webhook) and email (SMTP, e.g. Gmail with an App Password).

Sending happens on a small thread pool so a slow mail server never blocks the check loop.
Identical messages are de-duplicated for notify_dedup_seconds.
"""
from __future__ import annotations

import logging
import smtplib
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from email.message import EmailMessage

import requests

from . import metrics

log = logging.getLogger("healer.notify")

ICON = {"info": ":large_blue_circle:", "warning": ":warning:", "critical": ":rotating_light:"}


class Notifier:
    def __init__(self, cfg, clock=time.monotonic):
        self.cfg = cfg
        self.clock = clock
        self._sent: dict[str, float] = {}
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="notify")

    @property
    def channels(self) -> list[str]:
        ch = []
        if self.cfg.slack_webhook_url:
            ch.append("slack")
        if self.cfg.smtp_user and self.cfg.smtp_password and self.cfg.alert_email_to:
            ch.append("email")
        return ch

    def should_send(self, key: str) -> bool:
        now = self.clock()
        last = self._sent.get(key)
        if last is not None and now - last < self.cfg.notify_dedup_seconds:
            return False
        self._sent[key] = now
        return True

    def send(self, severity: str, title: str, body: str, key: str | None = None) -> bool:
        """Queue a notification. Returns False if it was de-duplicated or no channel is configured."""
        if not self.channels:
            return False
        if not self.should_send(key or f"{severity}:{title}"):
            return False
        self._pool.submit(self._deliver, severity, title, body)
        return True

    def _deliver(self, severity: str, title: str, body: str) -> None:
        prefix = f"[{self.cfg.cluster_name}] [{severity.upper()}]"
        if self.cfg.slack_webhook_url:
            try:
                r = requests.post(self.cfg.slack_webhook_url, timeout=10, json={
                    "text": f"{ICON.get(severity, '')} *{prefix} {title}*\n{body}"})
                r.raise_for_status()
                metrics.NOTIFICATIONS.labels("slack", severity, "ok").inc()
            except Exception as e:  # noqa: BLE001 - never let notifications crash the healer
                metrics.NOTIFICATIONS.labels("slack", severity, "error").inc()
                log.warning("slack notification failed: %s", e)
        if "email" in self.channels:
            try:
                msg = EmailMessage()
                msg["Subject"] = f"{prefix} {title}"
                msg["From"] = self.cfg.smtp_user
                msg["To"] = self.cfg.alert_email_to
                msg.set_content(f"{body}\n\n-- Kubernetes health checker ({self.cfg.cluster_name})")
                with smtplib.SMTP(self.cfg.smtp_host, self.cfg.smtp_port, timeout=20) as s:
                    s.starttls(context=ssl.create_default_context())
                    s.login(self.cfg.smtp_user, self.cfg.smtp_password)
                    s.send_message(msg)
                metrics.NOTIFICATIONS.labels("email", severity, "ok").inc()
            except Exception as e:  # noqa: BLE001
                metrics.NOTIFICATIONS.labels("email", severity, "error").inc()
                log.warning("email notification failed: %s", e)
