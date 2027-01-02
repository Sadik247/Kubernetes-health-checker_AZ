#!/usr/bin/env bash
# Builds the health checker image, loads it into kind, deploys it with RBAC + ServiceMonitor,
# and installs the project alert rules.
source "$(dirname "$0")/lib.sh"
need docker kind kubectl

IMAGE="k8s-health-checker:0.1.2"

log "Building image $IMAGE"
docker build -t "$IMAGE" "$REPO_ROOT/healer"

log "Loading image into the kind cluster (no registry needed)"
kind load docker-image "$IMAGE" --name "$CLUSTER_NAME"

log "Deploying the healer (namespace healer)"
kubectl apply -k "$REPO_ROOT/deploy/healer"
# Force a fresh pod so a rebuilt image with the same tag is picked up
kubectl -n healer rollout restart deployment/k8s-health-checker >/dev/null
kubectl -n healer rollout status deployment/k8s-health-checker --timeout=180s

log "Installing project alert rules"
kubectl apply -f "$REPO_ROOT/monitoring/alert-rules.yaml"

log "Enabling HPAs for the GratitudeApp"
kubectl apply -k "$REPO_ROOT/apps/gratitude"

kubectl -n healer get pods -o wide
ok "Healer running"
echo "  Status page  http://$(public_ip):30800"
echo "  Logs         kubectl -n healer logs -f deploy/k8s-health-checker"
echo "  Audit only   kubectl -n healer logs deploy/k8s-health-checker | grep AUDIT"
