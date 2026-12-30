#!/usr/bin/env bash
# Test 5: load on the APIs -> HorizontalPodAutoscaler adds pods.
# Usage: chaos/05-load-test.sh [minutes]   (default 6)
# Expected: kubectl get hpa shows CPU above 60% and replicas going up to 4; after the load stops
# they scale back down (2 min stabilisation). HPAMaxedOut fires if it stays at 4 for 10 min.
source "$(dirname "$0")/lib.sh"
MIN=${1:-6}
log "Starting 10 load generators for $MIN minutes"
kubectl apply -f - <<'YAML'
apiVersion: apps/v1
kind: Deployment
metadata: { name: load-generator, namespace: chaos, labels: { chaos: "true" } }
spec:
  replicas: 10
  selector: { matchLabels: { app: load-generator } }
  template:
    metadata: { labels: { app: load-generator, chaos: "true" } }
    spec:
      containers:
        - name: load
          image: busybox:1.37
          command: ["sh", "-c", "while true; do for s in api-gateway-cluster-ip-service.gratitude:5000 moods-api-cluster-ip-service.gratitude:5002 stats-api-cluster-ip-service.gratitude:5003; do wget -q -T 2 -O /dev/null http://$s/healthz; done; done"]
          resources: { requests: { cpu: 20m, memory: 8Mi }, limits: { cpu: 200m, memory: 32Mi } }
YAML
echo "Watch:  kubectl -n gratitude get hpa -w"
echo "        kubectl -n gratitude top pods"
sleep $((MIN * 60))
log "Stopping load"
kubectl -n chaos delete deployment load-generator --wait=false
ok "Load stopped. HPAs scale back down after ~2 minutes."
