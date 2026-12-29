#!/bin/bash
# Azure custom_data (cloud-init): runs once as root on first boot.
# Installs Docker, kind, kubectl, Helm and helper tools for the lab VM.
# Progress log: /var/log/k8s-hc-bootstrap.log   Done marker: /var/lib/k8s-hc-bootstrap.done
set -euxo pipefail
exec > >(tee -a /var/log/k8s-hc-bootstrap.log) 2>&1

export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y ca-certificates curl git jq make unzip python3 python3-pip python3-venv docker.io

systemctl enable --now docker

# The VM admin user (created by cloud-init before this script runs), e.g. azureuser
ADMIN_USER="$(getent passwd 1000 | cut -d: -f1)"
ADMIN_USER="${ADMIN_USER:-azureuser}"
usermod -aG docker "$ADMIN_USER"

# Kernel limits recommended by kind for multi-node clusters
cat >/etc/sysctl.d/99-kind.conf <<'SYSCTL'
fs.inotify.max_user_watches = 524288
fs.inotify.max_user_instances = 512
SYSCTL
sysctl --system

# kubectl (latest stable)
KUBECTL_VERSION="$(curl -fsSL https://dl.k8s.io/release/stable.txt)"
curl -fsSLo /usr/local/bin/kubectl "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/amd64/kubectl"
chmod +x /usr/local/bin/kubectl

# kind (latest release)
curl -fsSLo /usr/local/bin/kind https://github.com/kubernetes-sigs/kind/releases/latest/download/kind-linux-amd64
chmod +x /usr/local/bin/kind

# Helm 3
curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash

# Convenience for the admin user
cat >>"/home/$ADMIN_USER/.bashrc" <<'RC'
alias k=kubectl
source <(kubectl completion bash)
complete -o default -F __start_kubectl k
RC

touch /var/lib/k8s-hc-bootstrap.done
echo "Bootstrap finished: $(date -Is)"
