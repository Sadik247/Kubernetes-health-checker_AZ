"""Settings, read once from environment variables (set by the ConfigMap / Secret)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


def _list(name: str, default: str) -> list[str]:
    return [x.strip() for x in os.getenv(name, default).split(",") if x.strip()]


@dataclass
class Config:
    # loop
    check_interval: int = 30
    dry_run: bool = False

    # scope: empty namespaces list = all namespaces except the excluded ones
    namespaces: list[str] = field(default_factory=list)
    exclude_namespaces: list[str] = field(default_factory=lambda: [
        "kube-system", "kube-public", "kube-node-lease", "local-path-storage",
        "ingress-nginx", "monitoring", "healer"])

    # pod healing
    crashloop_restart_threshold: int = 3      # restarts before the healer steps in
    pending_alert_seconds: int = 300          # unschedulable longer than this -> alert
    not_ready_alert_seconds: int = 300        # running but not ready longer than this -> alert

    # safety guards
    action_cooldown_seconds: int = 120        # per workload, between two actions
    max_heals_per_workload: int = 3           # within heal_window_seconds, then escalate
    heal_window_seconds: int = 1800
    max_actions_per_cycle: int = 5            # blast-radius limit

    # node healing
    node_healing_enabled: bool = True
    node_notready_grace_seconds: int = 60
    node_cpu_alert_percent: int = 85
    node_memory_alert_percent: int = 85

    # notifications
    notify_actions: bool = True
    notify_dedup_seconds: int = 600
    slack_webhook_url: str = ""
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    alert_email_to: str = ""

    # misc
    cluster_name: str = "kind-hc"
    audit_log_path: str = "/data/audit.jsonl"
    http_port: int = 8080

    @classmethod
    def from_env(cls) -> "Config":
        c = cls()
        c.check_interval = _int("CHECK_INTERVAL_SECONDS", c.check_interval)
        c.dry_run = _bool("DRY_RUN", c.dry_run)
        c.namespaces = _list("WATCH_NAMESPACES", "")
        c.exclude_namespaces = _list("EXCLUDE_NAMESPACES", ",".join(c.exclude_namespaces))
        c.crashloop_restart_threshold = _int("CRASHLOOP_RESTART_THRESHOLD", c.crashloop_restart_threshold)
        c.pending_alert_seconds = _int("PENDING_ALERT_SECONDS", c.pending_alert_seconds)
        c.not_ready_alert_seconds = _int("NOT_READY_ALERT_SECONDS", c.not_ready_alert_seconds)
        c.action_cooldown_seconds = _int("ACTION_COOLDOWN_SECONDS", c.action_cooldown_seconds)
        c.max_heals_per_workload = _int("MAX_HEALS_PER_WORKLOAD", c.max_heals_per_workload)
        c.heal_window_seconds = _int("HEAL_WINDOW_SECONDS", c.heal_window_seconds)
        c.max_actions_per_cycle = _int("MAX_ACTIONS_PER_CYCLE", c.max_actions_per_cycle)
        c.node_healing_enabled = _bool("NODE_HEALING_ENABLED", c.node_healing_enabled)
        c.node_notready_grace_seconds = _int("NODE_NOTREADY_GRACE_SECONDS", c.node_notready_grace_seconds)
        c.node_cpu_alert_percent = _int("NODE_CPU_ALERT_PERCENT", c.node_cpu_alert_percent)
        c.node_memory_alert_percent = _int("NODE_MEMORY_ALERT_PERCENT", c.node_memory_alert_percent)
        c.notify_actions = _bool("NOTIFY_ACTIONS", c.notify_actions)
        c.notify_dedup_seconds = _int("NOTIFY_DEDUP_SECONDS", c.notify_dedup_seconds)
        c.slack_webhook_url = os.getenv("SLACK_WEBHOOK_URL", "")
        c.smtp_host = os.getenv("SMTP_HOST", c.smtp_host)
        c.smtp_port = _int("SMTP_PORT", c.smtp_port)
        c.smtp_user = os.getenv("SMTP_USER", "")
        c.smtp_password = os.getenv("SMTP_PASSWORD", "")
        c.alert_email_to = os.getenv("ALERT_EMAIL_TO", "")
        c.cluster_name = os.getenv("CLUSTER_NAME", c.cluster_name)
        c.audit_log_path = os.getenv("AUDIT_LOG_PATH", c.audit_log_path)
        c.http_port = _int("HTTP_PORT", c.http_port)
        return c

    def watches(self, namespace: str) -> bool:
        if self.namespaces:
            return namespace in self.namespaces
        return namespace not in self.exclude_namespaces
