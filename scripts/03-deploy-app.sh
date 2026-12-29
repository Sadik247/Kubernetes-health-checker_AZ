#!/usr/bin/env bash
# Deploys the GratitudeApp (workload we monitor and heal) into the 'gratitude' namespace.
source "$(dirname "$0")/lib.sh"
need kubectl

log "Applying GratitudeApp manifests (kustomize)"
kubectl apply -k "$REPO_ROOT/apps/gratitude"

log "Waiting for deployments to become available"
kubectl -n gratitude wait --for=condition=Available deployment --all --timeout=600s || true
kubectl -n gratitude get pods -o wide

ok "GratitudeApp deployed: http://$(public_ip)"
