#!/usr/bin/env bash
# Node autoscaling demo on a short-lived AKS cluster. Run on the LAPTOP (Git Bash), repo root.
# Needs: az login, terraform, kubectl.
#   scripts/aks-autoscaling-demo.sh up          create AKS (1 node, autoscaler 1..3)       ~6-8 min
#   scripts/aks-autoscaling-demo.sh scale-up    10 pods x 500m CPU -> Pending -> nodes added ~3-5 min
#   scripts/aks-autoscaling-demo.sh status      nodes, pods, autoscaler status
#   scripts/aks-autoscaling-demo.sh scale-down  remove the load -> nodes removed             ~3-6 min
#   scripts/aks-autoscaling-demo.sh down        terraform destroy (stop paying)              ~5-8 min
set -euo pipefail
cd "$(dirname "$0")/../terraform-aks"
CTX=aks-demo
k() { kubectl --context "$CTX" "$@"; }
log() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }

case "${1:-status}" in
  up)
    [ -f terraform.tfvars ] || cp terraform.tfvars.example terraform.tfvars
    grep -q '00000000-0000' terraform.tfvars && { echo "Put your subscription_id into terraform-aks/terraform.tfvars first"; exit 1; }
    terraform init -input=false
    terraform apply -auto-approve
    eval "$(terraform output -raw get_credentials)"
    k get nodes -o wide ;;
  scale-up)
    log "Deploying 'inflate': pause containers that each reserve 500m CPU"
    k apply -f - <<'YAML'
apiVersion: apps/v1
kind: Deployment
metadata: { name: inflate, namespace: default }
spec:
  replicas: 0
  selector: { matchLabels: { app: inflate } }
  template:
    metadata: { labels: { app: inflate } }
    spec:
      terminationGracePeriodSeconds: 0
      containers:
        - name: pause
          image: registry.k8s.io/pause:3.10
          resources: { requests: { cpu: 500m, memory: 256Mi } }
YAML
    k scale deployment inflate --replicas=10
    log "Pods that do not fit stay Pending; the Cluster Autoscaler adds nodes (max 3)"
    echo "Watch in another window:  kubectl --context $CTX get nodes -w"
    echo "                          kubectl --context $CTX get pods -o wide -w"
    k get pods -o wide ;;
  status)
    k get nodes -o wide
    k get pods -o wide
    log "Cluster Autoscaler status"
    k -n kube-system get configmap cluster-autoscaler-status -o jsonpath='{.data.status}' 2>/dev/null | head -40 || true
    echo
    k get events -A --field-selector source=cluster-autoscaler --sort-by=.lastTimestamp 2>/dev/null | tail -15 || true ;;
  scale-down)
    k scale deployment inflate --replicas=0
    log "Load removed. Unneeded nodes are removed after ~2 min idle (scale_down_unneeded), watch:"
    echo "  kubectl --context $CTX get nodes -w" ;;
  down)
    terraform destroy -auto-approve
    kubectl config delete-context "$CTX" >/dev/null 2>&1 || true
    echo "AKS demo cluster deleted." ;;
  *)
    echo "usage: $0 up|scale-up|status|scale-down|down"; exit 1 ;;
esac
