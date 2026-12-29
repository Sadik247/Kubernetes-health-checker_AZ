#!/usr/bin/env bash
# Run on your LAPTOP (Git Bash) from the repo root. Needs: az login, terraform apply done.
# Usage: scripts/vm.sh start|stop|status|ssh
# 'stop' DEALLOCATES the VM, so compute billing stops; you pay only for the disk and the static IP.
set -euo pipefail
cd "$(dirname "$0")/../terraform"

RG=$(terraform output -raw resource_group)
VM=$(terraform output -raw vm_name)
IP=$(terraform output -raw public_ip)
USR=$(terraform output -raw admin_username)

case "${1:-status}" in
  start)
    az vm start -g "$RG" -n "$VM" -o none
    echo "VM running: $IP  (kind containers restart automatically; give it ~2 minutes, then run scripts/00-resume.sh on the VM)" ;;
  stop)
    az vm deallocate -g "$RG" -n "$VM" -o none
    echo "VM deallocated. Compute billing stopped." ;;
  status)
    az vm get-instance-view -g "$RG" -n "$VM" \
      --query "{vm:name, size:hardwareProfile.vmSize, power:instanceView.statuses[1].displayStatus}" -o table ;;
  ssh)
    exec ssh -o StrictHostKeyChecking=accept-new -i k8s-health-checker.pem "$USR@$IP" ;;
  *)
    echo "usage: $0 start|stop|status|ssh"; exit 1 ;;
esac
