#!/usr/bin/env bash
# Test 1: a container that keeps crashing.
# Expected: after 3 restarts the healer restarts the pod (audit 'heal'), up to 3 times within
# 30 min, then escalates (audit 'escalate', critical email/Slack, alert HealerManualInterventionRequired).
source "$(dirname "$0")/lib.sh"
log "Deploying chaos/crashloop (exits with code 1 five seconds after start)"
kubectl apply -f - <<'YAML'
apiVersion: apps/v1
kind: Deployment
metadata: { name: crashloop, namespace: chaos, labels: { chaos: "true" } }
spec:
  replicas: 1
  selector: { matchLabels: { app: crashloop } }
  template:
    metadata: { labels: { app: crashloop, chaos: "true" } }
    spec:
      containers:
        - name: app
          image: busybox:1.37
          command: ["sh", "-c", "echo starting; sleep 5; echo 'fatal: cannot connect to database'; exit 1"]
          resources: { requests: { cpu: 5m, memory: 8Mi }, limits: { cpu: 50m, memory: 32Mi } }
YAML
watch_hint
echo "  kubectl -n chaos get pods -w"
echo "Timeline: ~2 min to reach 3 restarts -> healer restart; escalation after the 4th detection (~10 min)."
