#!/usr/bin/env bash
# Shared helpers for the VM-side scripts.
set -euo pipefail

# shellcheck disable=SC2034
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck disable=SC2034
CLUSTER_NAME="hc"

log()  { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
ok()   { printf '\033[1;32m✔ %s\033[0m\n' "$*"; }
die()  { printf '\033[1;31m✘ %s\033[0m\n' "$*" >&2; exit 1; }

need() {
  for c in "$@"; do command -v "$c" >/dev/null 2>&1 || die "'$c' not found. Is the bootstrap finished? (ls /var/lib/k8s-hc-bootstrap.done)"; done
}

# Public IP of this VM (Azure IMDS does not report Standard-SKU public IPs, so ask an echo service)
public_ip() {
  curl -fsS -m 5 https://checkip.amazonaws.com 2>/dev/null | tr -d '[:space:]' || echo "localhost"
}

# helm upgrade/install of kube-prometheus-stack with the base values plus, if present,
# the Alertmanager routing rendered by scripts/05-configure-alerts.sh
helm_kps() {
  local extra=()
  [ -f "$HOME/.k8s-hc/alertmanager-values.json" ] && extra=(-f "$HOME/.k8s-hc/alertmanager-values.json")
  helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null 2>&1 || true
  helm repo update prometheus-community >/dev/null
  helm upgrade --install kps prometheus-community/kube-prometheus-stack --namespace monitoring \
    -f "$REPO_ROOT/monitoring/kube-prometheus-stack-values.yaml" "${extra[@]}" --wait --timeout 10m
}
