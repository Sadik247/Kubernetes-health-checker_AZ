#!/usr/bin/env bash
# Connects notifications: Gmail (App Password) and optionally Slack (incoming webhook).
# Values can come from environment variables or are asked for interactively:
#   ALERT_EMAIL_TO      where alerts are sent (e.g. your Gmail address)
#   SMTP_USER           Gmail account that sends them
#   SMTP_APP_PASSWORD   16-character Gmail App Password (not your normal password)
#   SLACK_WEBHOOK_URL   optional, https://hooks.slack.com/services/...
# Secrets are stored only as Kubernetes Secrets, never in Git.
source "$(dirname "$0")/lib.sh"
need kubectl helm python3

ask() {  # ask VAR "prompt" [secret]
  local var=$1 prompt=$2 secret=${3:-}
  if [ -z "${!var:-}" ]; then
    if [ -n "$secret" ]; then read -r -s -p "$prompt: " "${var?}"; echo; else read -r -p "$prompt: " "${var?}"; fi
  fi
}
ask SMTP_USER "Gmail address that SENDS alerts"
ask ALERT_EMAIL_TO "Email address that RECEIVES alerts (Enter = same)"
ALERT_EMAIL_TO=${ALERT_EMAIL_TO:-$SMTP_USER}
ask SMTP_APP_PASSWORD "Gmail App Password (16 letters, spaces are fine)" secret
SMTP_APP_PASSWORD=${SMTP_APP_PASSWORD// /}
if [ -z "${SLACK_WEBHOOK_URL+x}" ]; then read -r -p "Slack webhook URL (Enter to skip): " SLACK_WEBHOOK_URL; fi
HAS_SLACK=false; [ -n "$SLACK_WEBHOOK_URL" ] && HAS_SLACK=true
[ -n "$SMTP_USER" ] && [ -n "$SMTP_APP_PASSWORD" ] || die "Gmail address and App Password are required"

log "Storing secrets in the cluster"
kubectl create namespace healer --dry-run=client -o yaml | kubectl apply -f - >/dev/null
kubectl -n monitoring create secret generic alertmanager-notify \
  --from-literal=smtp-password="$SMTP_APP_PASSWORD" \
  --from-literal=slack-webhook="${SLACK_WEBHOOK_URL:-https://hooks.slack.com/services/not-configured}" \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl -n healer create secret generic healer-notify \
  --from-literal=SMTP_USER="$SMTP_USER" \
  --from-literal=SMTP_PASSWORD="$SMTP_APP_PASSWORD" \
  --from-literal=ALERT_EMAIL_TO="$ALERT_EMAIL_TO" \
  --from-literal=SLACK_WEBHOOK_URL="${SLACK_WEBHOOK_URL:-}" \
  --dry-run=client -o yaml | kubectl apply -f -

CHANNELS="email"; [ "$HAS_SLACK" = true ] && CHANNELS="email + Slack"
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
