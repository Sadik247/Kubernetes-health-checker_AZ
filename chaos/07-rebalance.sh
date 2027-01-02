#!/usr/bin/env bash
# Test 7: resource balancing.
# Shows how GratitudeApp pods are spread over the workers, runs the descheduler once, and shows
# the spread again. Most visible right after test 4 (node failure + --restore), when every pod
# sits on one worker.
source "$(dirname "$0")/lib.sh"

spread() {
  echo "Pods per node (namespace gratitude):"
  kubectl -n gratitude get pods -o jsonpath='{range .items[*]}{.spec.nodeName}{"\n"}{end}' | sort | uniq -c
}

log "Before"; spread
JOB="descheduler-manual-$(date +%s)"
log "Running the descheduler now (job $JOB)"
kubectl -n kube-system create job "$JOB" --from=cronjob/descheduler >/dev/null
kubectl -n kube-system wait --for=condition=complete "job/$JOB" --timeout=180s || true
kubectl -n kube-system logs "job/$JOB" | grep -iE "evicted|Number of evicted" | tail -15 || true
log "Waiting 45 s for evicted pods to be rescheduled"; sleep 45
log "After"; spread
kubectl -n kube-system delete job "$JOB" --wait=false >/dev/null
