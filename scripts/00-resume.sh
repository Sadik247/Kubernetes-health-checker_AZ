#!/usr/bin/env bash
# Run on the VM after 'scripts/vm.sh start'. Makes sure the kind node containers are up.
source "$(dirname "$0")/lib.sh"
need docker kubectl kind

for n in $(kind get nodes --name "$CLUSTER_NAME" 2>/dev/null); do
  if [ "$(docker inspect -f '{{.State.Running}}' "$n")" != "true" ]; then
    log "Starting stopped node container $n"; docker start "$n" >/dev/null
  fi
done
kubectl wait --for=condition=Ready nodes --all --timeout=300s
ok "Cluster is back"
"$(dirname "$0")/status.sh"
