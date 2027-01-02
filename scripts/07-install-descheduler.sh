#!/usr/bin/env bash
# Resource balancing: topology spread for the autoscaled APIs + Kubernetes Descheduler (CronJob).
source "$(dirname "$0")/lib.sh"
need kubectl helm

log "Applying spread constraints to the GratitudeApp APIs"
kubectl apply -k "$REPO_ROOT/apps/gratitude"

log "Installing the Kubernetes Descheduler (runs every 5 minutes)"
helm repo add descheduler https://kubernetes-sigs.github.io/descheduler/ >/dev/null 2>&1 || true
helm repo update descheduler >/dev/null
helm upgrade --install descheduler descheduler/descheduler --namespace kube-system \
  -f "$REPO_ROOT/cluster/descheduler-values.yaml" --wait --timeout 5m

kubectl -n kube-system get cronjob descheduler
ok "Descheduler installed. Run it now with: chaos/07-rebalance.sh"
