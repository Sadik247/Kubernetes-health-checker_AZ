#!/usr/bin/env bash
# Test 3: dead pods that clutter the cluster.
#  a) a bare pod that exits with an error (phase Failed)
#  b) a pod the kubelet EVICTS because it writes more than its ephemeral-storage limit
# Expected: the healer deletes both (audit 'heal' with action delete_pod, kinds FailedPod / Evicted).
source "$(dirname "$0")/lib.sh"
log "Creating a pod that fails"
kubectl apply -f - <<'YAML'
apiVersion: v1
kind: Pod
metadata: { name: failed-job-leftover, namespace: chaos, labels: { chaos: "true" } }
spec:
  restartPolicy: Never
  containers:
    - name: app
      image: busybox:1.37
      command: ["sh", "-c", "echo 'doing work'; sleep 3; exit 2"]
      resources: { requests: { cpu: 5m, memory: 8Mi }, limits: { cpu: 50m, memory: 32Mi } }
YAML
log "Creating a pod that will be evicted (writes 60 MB with a 20 MB ephemeral-storage limit)"
kubectl apply -f - <<'YAML'
apiVersion: v1
kind: Pod
metadata: { name: disk-hog, namespace: chaos, labels: { chaos: "true" } }
spec:
  restartPolicy: Never
  containers:
    - name: app
      image: busybox:1.37
      command: ["sh", "-c", "dd if=/dev/zero of=/tmp/fill bs=1M count=60; sleep 3600"]
      resources:
        requests: { cpu: 5m, memory: 8Mi, ephemeral-storage: 10Mi }
        limits:   { cpu: 50m, memory: 32Mi, ephemeral-storage: 20Mi }
YAML
watch_hint
echo "  kubectl -n chaos get pods -w      # disk-hog -> Error/Evicted within ~1 min, then disappears"
