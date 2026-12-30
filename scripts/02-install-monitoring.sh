#!/usr/bin/env bash
# Installs Prometheus, Alertmanager, Grafana, node-exporter and kube-state-metrics
# (kube-prometheus-stack) into the 'monitoring' namespace.
# Grafana admin password: set GRAFANA_ADMIN_PASSWORD, otherwise one is generated and printed.
source "$(dirname "$0")/lib.sh"
need kubectl helm

kubectl create namespace monitoring --dry-run=client -o yaml | kubectl apply -f -

if ! kubectl -n monitoring get secret grafana-admin >/dev/null 2>&1; then
  PASS="${GRAFANA_ADMIN_PASSWORD:-$(head -c 18 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 16)}"
  kubectl -n monitoring create secret generic grafana-admin \
    --from-literal=admin-user=admin --from-literal=admin-password="$PASS"
  ok "Grafana admin password stored in secret monitoring/grafana-admin"
fi

log "Installing kube-prometheus-stack"
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null 2>&1 || true
helm repo update prometheus-community >/dev/null
# Keep the Gmail/Slack routing if scripts/05-configure-alerts.sh was run before
EXTRA=()
[ -f "$HOME/.k8s-hc/alertmanager-values.json" ] && EXTRA=(-f "$HOME/.k8s-hc/alertmanager-values.json")
helm upgrade --install kps prometheus-community/kube-prometheus-stack \
  --namespace monitoring \
  -f "$REPO_ROOT/monitoring/kube-prometheus-stack-values.yaml" "${EXTRA[@]}" \
  --wait --timeout 10m

kubectl -n monitoring get pods
IP=$(public_ip)
ok "Monitoring ready"
echo "  Grafana      http://$IP:30300  (user: admin, password: kubectl -n monitoring get secret grafana-admin -o jsonpath='{.data.admin-password}' | base64 -d)"
echo "  Prometheus   http://$IP:30090"
echo "  Alertmanager http://$IP:30093"
