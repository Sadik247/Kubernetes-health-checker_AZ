#!/usr/bin/env bash
# Creates the 3-node kind cluster and installs metrics-server + ingress-nginx.
source "$(dirname "$0")/lib.sh"
need docker kind kubectl helm

if kind get clusters 2>/dev/null | grep -qx "$CLUSTER_NAME"; then
  ok "kind cluster '$CLUSTER_NAME' already exists"
else
  log "Creating kind cluster '$CLUSTER_NAME' (1 control plane + 2 workers)"
  kind create cluster --config "$REPO_ROOT/cluster/kind-config.yaml" --wait 180s
fi

log "Waiting for all nodes to be Ready"
kubectl wait --for=condition=Ready nodes --all --timeout=300s
kubectl get nodes -o wide

log "Installing metrics-server (needed for kubectl top and HPA)"
helm repo add metrics-server https://kubernetes-sigs.github.io/metrics-server/ >/dev/null 2>&1 || true
helm repo update metrics-server >/dev/null
helm upgrade --install metrics-server metrics-server/metrics-server \
  --namespace kube-system \
  --set 'args={--kubelet-insecure-tls}' \
  --wait --timeout 5m

log "Installing ingress-nginx (kind provider)"
kubectl apply -f https://raw.githubusercontent.com/kubernetes/ingress-nginx/main/deploy/static/provider/kind/deploy.yaml
# Make sure the controller runs on the control-plane node with host ports 80/443 (see the patch file)
kubectl -n ingress-nginx patch deployment ingress-nginx-controller \
  --patch-file "$REPO_ROOT/cluster/ingress-nginx-kind-patch.yaml"
kubectl -n ingress-nginx patch service ingress-nginx-controller -p '{"spec":{"type":"NodePort"}}'
kubectl -n ingress-nginx rollout status deployment/ingress-nginx-controller --timeout=300s
kubectl -n ingress-nginx get pods -o wide

ok "Cluster ready"
