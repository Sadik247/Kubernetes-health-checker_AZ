#!/usr/bin/env bash
# Shared helpers for the failure tests. All test objects live in the 'chaos' namespace
# with label chaos=true, so cleanup.sh can remove everything in one go.
# shellcheck source=../scripts/lib.sh
source "$(dirname "$0")/../scripts/lib.sh"
need kubectl
kubectl create namespace chaos --dry-run=client -o yaml | kubectl apply -f - >/dev/null
watch_hint() {
  echo
  echo "Watch the healer react:"
  echo "  kubectl -n healer logs -f deploy/k8s-health-checker | grep -E 'AUDIT|issue'"
  echo "  Status page: http://$(public_ip):30800"
}
