#!/usr/bin/env bash
# Installs the project Grafana dashboards (Cluster Health, Auto-Healing) and the Infinity plugin
# + "Healer API" data source that feeds the audit-log table.
source "$(dirname "$0")/lib.sh"
need kubectl helm

log "Updating Grafana (Infinity plugin, Healer API data source, dashboard folders)"
helm_kps

log "Installing dashboards"
kubectl apply -k "$REPO_ROOT/monitoring/dashboards"
kubectl -n monitoring rollout status deployment/kps-grafana --timeout=300s

ok "Dashboards installed (folder 'K8s Health Checker')"
echo "  Cluster health  http://$(public_ip):30300/d/k8s-hc-cluster-health"
echo "  Auto-healing    http://$(public_ip):30300/d/k8s-hc-auto-healing"
