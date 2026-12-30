#!/usr/bin/env bash
# Test 6: a deployment with an image that does not exist.
# Expected: the healer does NOT restart it (restarting cannot fix a wrong image). It sends one
# warning notification (ImagePullBackOff) and ImagePullFailing fires after 3 minutes.
source "$(dirname "$0")/lib.sh"
kubectl apply -f - <<'YAML'
apiVersion: apps/v1
kind: Deployment
metadata: { name: bad-image, namespace: chaos, labels: { chaos: "true" } }
spec:
  replicas: 1
  selector: { matchLabels: { app: bad-image } }
  template:
    metadata: { labels: { app: bad-image, chaos: "true" } }
    spec:
      containers:
        - name: app
          image: nginx:this-tag-does-not-exist-123
          resources: { requests: { cpu: 5m, memory: 8Mi }, limits: { cpu: 50m, memory: 32Mi } }
YAML
watch_hint
