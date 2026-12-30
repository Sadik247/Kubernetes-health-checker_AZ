#!/usr/bin/env bash
# Test 4: a worker node dies.
# Stops the kind node container of the worker that does NOT run Postgres (Postgres uses a
# node-local volume, so it cannot move). Kubernetes marks the node NotReady after ~40-50 s.
# Expected: NodeNotReady critical alert; after the 60 s grace the healer cordons the node and
# force-moves its pods to the healthy worker. Run with --restore to bring the node back; the
# healer then uncordons it (audit kind NodeRecovered).
source "$(dirname "$0")/lib.sh"
need docker

if [ "${1:-}" = "--restore" ]; then
  for n in hc-worker hc-worker2; do
    if [ "$(docker inspect -f '{{.State.Running}}' "$n")" != "true" ]; then
      log "Starting node $n"; docker start "$n" >/dev/null
    fi
  done
  kubectl wait --for=condition=Ready nodes --all --timeout=180s
  ok "Nodes Ready. The healer will uncordon within one check cycle."
  kubectl get nodes
  exit 0
fi

PG_NODE=$(kubectl -n gratitude get pod -l component=postgres -o jsonpath='{.items[0].spec.nodeName}')
TARGET=hc-worker2; [ "$PG_NODE" = "hc-worker2" ] && TARGET=hc-worker
log "Postgres runs on $PG_NODE, so the test stops $TARGET"
echo "Pods currently on $TARGET:"
kubectl get pods -A -o wide --field-selector spec.nodeName="$TARGET" | grep -vE 'kindnet|kube-proxy|node-exporter' || true

log "Stopping node container $TARGET (simulated machine failure) at $(date +%T)"
docker stop "$TARGET" >/dev/null
watch_hint
echo "  kubectl get nodes -w"
echo "  kubectl -n gratitude get pods -o wide -w"
echo
echo "When done: chaos/04-node-failure.sh --restore"
