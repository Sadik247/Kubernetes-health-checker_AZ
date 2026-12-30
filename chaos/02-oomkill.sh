#!/usr/bin/env bash
# Test 2: a container that runs out of memory (OOMKilled) and then crash loops.
# Expected: PodOOMKilled warning alert; healer restarts it with the hint "memory limit too low?".
source "$(dirname "$0")/lib.sh"
log "Deploying chaos/memory-hog (32Mi limit, keeps allocating memory)"
kubectl apply -f - <<'YAML'
apiVersion: apps/v1
kind: Deployment
metadata: { name: memory-hog, namespace: chaos, labels: { chaos: "true" } }
spec:
  replicas: 1
  selector: { matchLabels: { app: memory-hog } }
  template:
    metadata: { labels: { app: memory-hog, chaos: "true" } }
    spec:
      containers:
        - name: app
          image: busybox:1.37
          command: ["sh", "-c", "echo allocating; a=x; while true; do a=$a$a; done"]
          resources: { requests: { cpu: 10m, memory: 16Mi }, limits: { cpu: 200m, memory: 32Mi } }
YAML
watch_hint
echo "  kubectl -n chaos describe pod -l app=memory-hog | grep -A3 'Last State'"
