#!/usr/bin/env python3
"""Render the Alertmanager part of the kube-prometheus-stack values as JSON (Helm accepts JSON).

Reads ALERT_EMAIL_TO, SMTP_USER (both optional: no email if empty) and HAS_SLACK from the environment.
Passwords and the webhook URL are NOT written here: Alertmanager reads them from the
'alertmanager-notify' Secret mounted at /etc/alertmanager/secrets/.

Routing (to whichever channels are configured: Slack and/or email):
  project=k8s-health-checker, severity=critical -> repeat every 1h
  project=k8s-health-checker, severity=warning  -> repeat every 4h
  everything else (chart defaults, info, Watchdog) -> not sent
"""
import json
import os
import sys

to = os.environ.get("ALERT_EMAIL_TO", "")
user = os.environ.get("SMTP_USER", "")
has_email = bool(to and user)
has_slack = os.environ.get("HAS_SLACK", "false") == "true"
if not (has_email or has_slack):
    sys.exit("configure at least one channel: Slack webhook or Gmail")
secret_dir = "/etc/alertmanager/secrets/alertmanager-notify"

subject = '[{{ .Status | toUpper }}{{ if eq .Status "firing" }}:{{ .Alerts.Firing | len }}{{ end }}] ' \
          '{{ .CommonLabels.severity | toUpper }} - {{ .CommonLabels.alertname }}'
text = ('{{ range .Alerts }}*{{ .Annotations.summary }}*\n{{ .Annotations.description }}\n'
        'Labels: {{ range .Labels.SortedPairs }}{{ .Name }}={{ .Value }} {{ end }}\n\n{{ end }}')


def receiver(name: str) -> dict:
    r = {"name": name}
    if has_email:
        r["email_configs"] = [{"to": to, "send_resolved": True, "headers": {"Subject": subject}}]
    if has_slack:
        r["slack_configs"] = [{"api_url_file": f"{secret_dir}/slack-webhook", "send_resolved": True,
                               "title": subject, "text": text}]
    return r


values = {
    "alertmanager": {
        "alertmanagerSpec": {"secrets": ["alertmanager-notify"]},
        "config": {
            "global": {"resolve_timeout": "5m"},
            "route": {
                "receiver": "null",
                "group_by": ["alertname", "namespace", "severity"],
                "group_wait": "30s",
                "group_interval": "5m",
                "repeat_interval": "4h",
                "routes": [
                    {"receiver": "null", "matchers": ['alertname="Watchdog"']},
                    {"receiver": "critical", "repeat_interval": "1h",
                     "matchers": ['project="k8s-health-checker"', 'severity="critical"']},
                    {"receiver": "warning", "repeat_interval": "4h",
                     "matchers": ['project="k8s-health-checker"', 'severity="warning"']},
                ],
            },
            "inhibit_rules": [
                # a critical alert silences the matching warning for the same thing
                {"source_matchers": ['severity="critical"'], "target_matchers": ['severity="warning"'],
                 "equal": ["namespace", "alertname"]},
                # while a node is down, do not also send pod alerts from that node
                {"source_matchers": ['alertname="NodeNotReady"'],
                 "target_matchers": ['alertname=~"PodCrashLooping|PodNotReadyTooLong"']},
            ],
            "receivers": [{"name": "null"}, receiver("critical"), receiver("warning")],
            "templates": ["/etc/alertmanager/config/*.tmpl"],
        },
    }
}
if has_email:
    values["alertmanager"]["config"]["global"].update({
        "smtp_smarthost": "smtp.gmail.com:587",
        "smtp_from": user,
        "smtp_auth_username": user,
        "smtp_auth_password_file": f"{secret_dir}/smtp-password",
        "smtp_require_tls": True,
    })
json.dump(values, sys.stdout, indent=2)
