#!/usr/bin/env bash
# Connects notifications: Slack (incoming webhook) and/or Gmail (App Password). At least one is needed.
# Values can come from environment variables or are asked for interactively:
#   SLACK_WEBHOOK_URL   https://hooks.slack.com/services/...   (Enter to skip)
#   SMTP_USER           Gmail account that sends alerts        (Enter to skip email)
#   ALERT_EMAIL_TO      where alerts are sent (default: SMTP_USER)
#   SMTP_APP_PASSWORD   16-character Gmail App Password (not your normal password)
# Secrets are stored only as Kubernetes Secrets, never in Git.
source "$(dirname "$0")/lib.sh"
need kubectl helm python3

if [ -z "${SLACK_WEBHOOK_URL+x}" ]; then read -r -s -p "Slack webhook URL (hidden; Enter to skip): " SLACK_WEBHOOK_URL; echo; fi
if [ -z "${SMTP_USER+x}" ]; then read -r -p "Gmail address that sends alerts (Enter to skip email): " SMTP_USER; fi
if [ -n "$SMTP_USER" ]; then
  if [ -z "${ALERT_EMAIL_TO:-}" ]; then read -r -p "Email that receives alerts (Enter = same): " ALERT_EMAIL_TO; fi
  ALERT_EMAIL_TO=${ALERT_EMAIL_TO:-$SMTP_USER}
  if [ -z "${SMTP_APP_PASSWORD:-}" ]; then read -r -s -p "Gmail App Password (hidden): " SMTP_APP_PASSWORD; echo; fi
  SMTP_APP_PASSWORD=${SMTP_APP_PASSWORD// /}
  [ -n "$SMTP_APP_PASSWORD" ] || die "Gmail App Password is required when a Gmail address is given"
else
  ALERT_EMAIL_TO=""; SMTP_APP_PASSWORD=""
fi
case "$SLACK_WEBHOOK_URL" in ""|https://hooks.slack.com/*) ;; *) die "Slack webhook must start with https://hooks.slack.com/" ;; esac
HAS_SLACK=false; [ -n "$SLACK_WEBHOOK_URL" ] && HAS_SLACK=true
[ "$HAS_SLACK" = true ] || [ -n "$SMTP_USER" ] || die "Configure at least one channel: Slack webhook or Gmail"
CHANNELS=""; [ "$HAS_SLACK" = true ] && CHANNELS="Slack"; [ -n "$SMTP_USER" ] && CHANNELS="${CHANNELS:+$CHANNELS + }email"

log "Storing secrets in the cluster"
kubectl create namespace healer --dry-run=client -o yaml | kubectl apply -f - >/dev/null
kubectl -n monitoring create secret generic alertmanager-notify \
  --from-literal=smtp-password="${SMTP_APP_PASSWORD:-not-configured}" \
  --from-literal=slack-webhook="${SLACK_WEBHOOK_URL:-https://hooks.slack.com/services/not-configured}" \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl -n healer create secret generic healer-notify \
  --from-literal=SMTP_USER="$SMTP_USER" \
  --from-literal=SMTP_PASSWORD="$SMTP_APP_PASSWORD" \
  --from-literal=ALERT_EMAIL_TO="$ALERT_EMAIL_TO" \
  --from-literal=SLACK_WEBHOOK_URL="${SLACK_WEBHOOK_URL:-}" \
  --dry-run=client -o yaml | kubectl apply -f -

log "Rendering Alertmanager routing (critical + warning -> $CHANNELS)"
OVERLAY_DIR="$HOME/.k8s-hc"; mkdir -p "$OVERLAY_DIR"
ALERT_EMAIL_TO="$ALERT_EMAIL_TO" SMTP_USER="$SMTP_USER" HAS_SLACK="$HAS_SLACK" \
  python3 "$REPO_ROOT/monitoring/render-alertmanager-values.py" > "$OVERLAY_DIR/alertmanager-values.json"

log "Upgrading kube-prometheus-stack with the new Alertmanager config"
helm upgrade kps prometheus-community/kube-prometheus-stack -n monitoring \
  -f "$REPO_ROOT/monitoring/kube-prometheus-stack-values.yaml" \
  -f "$OVERLAY_DIR/alertmanager-values.json" --wait --timeout 10m

kubectl apply -f "$REPO_ROOT/monitoring/alert-rules.yaml"
if kubectl -n healer get deploy k8s-health-checker >/dev/null 2>&1; then
  kubectl -n healer rollout restart deployment/k8s-health-checker
  kubectl -n healer rollout status deployment/k8s-health-checker --timeout=180s
fi
ok "Notifications configured. The healer sends a 'Health checker started' message within a minute."
echo "  Alertmanager: http://$(public_ip):30093  (Status page shows the loaded config)"
