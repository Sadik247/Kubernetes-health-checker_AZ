#!/usr/bin/env bash
# Quick health snapshot of the lab cluster.
source "$(dirname "$0")/lib.sh"
need kubectl

log "Nodes";           kubectl get nodes -o wide
log "Node usage";      kubectl top nodes 2>/dev/null || echo "(metrics-server not ready yet)"
log "Pods not Running/Completed"
kubectl get pods -A --field-selector=status.phase!=Running,status.phase!=Succeeded 2>/dev/null || true
log "GratitudeApp";    kubectl -n gratitude get pods,svc,ingress 2>/dev/null || true
log "Monitoring";      kubectl -n monitoring get pods 2>/dev/null || true
IP=$(public_ip)
log "URLs"
echo "  App          http://$IP"
echo "  Grafana      http://$IP:30300"
echo "  Prometheus   http://$IP:30090"
echo "  Alertmanager http://$IP:30093"
