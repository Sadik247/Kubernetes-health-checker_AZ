#!/usr/bin/env bash
# Removes every failure test and brings stopped nodes back.
source "$(dirname "$0")/lib.sh"
"$(dirname "$0")/04-node-failure.sh" --restore || true
log "Deleting chaos namespace"
kubectl delete namespace chaos --wait=true
ok "Clean. Escalations expire after HEAL_WINDOW_SECONDS (30 min) or restart the healer:"
echo "  kubectl -n healer rollout restart deploy/k8s-health-checker"
