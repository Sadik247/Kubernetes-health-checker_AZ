# Kubernetes Cluster Health Checker and Auto-Healing (Azure)

Course final project. An automated health checker and auto-healer for Kubernetes, with monitoring, alerting and a dashboard.
- **Health checker:** watches nodes, pods and resource usage.
- **Auto-healer:** fixes common failures such as crash-looping pods, evicted pods and NotReady nodes, and scales workloads when needed.
- **Audit and alerts:** every action is logged and alerts are sent to the team.
- **Dashboard:** Grafana shows health and the healing history.

| Component | Tool |
|---|---|
| Lab infrastructure | Azure Linux VM (Terraform, azurerm), Ubuntu 24.04, Central India |
| Kubernetes | kind: 3 nodes (1 control plane + 2 workers) on the VM |
| Workload being monitored | [GratitudeApp](https://github.com/UnpredictablePrashant/GratitudeApp): 9 microservices + Postgres |
| Metrics | Prometheus, node-exporter, kube-state-metrics, metrics-server |
| Alerts | Alertmanager, sending to Gmail and Slack |
| Dashboard | Grafana |
| Health checker / auto-healer | Python + Kubernetes API, containerised with Docker *(Day 2)* |

---

## Architecture

```
 Laptop (Terraform, Azure CLI, browser)
      │ SSH / HTTP from your IP only (NSG)
      ▼
 ┌──────────── Azure VM Standard_B4as_v2 (4 vCPU / 16 GiB, Ubuntu 24.04) ─────────────┐
 │  Docker ─ kind cluster "hc"                                                         │
 │   ┌ control-plane ┐  ┌ worker ┐  ┌ worker2 ┐                                         │
 │   ns gratitude   : GratitudeApp (client, api-gateway, gRPC services, Postgres)      │
 │   ns monitoring  : Prometheus · Alertmanager · Grafana · exporters                  │
 │   ns healer      : health checker + auto-healer (Day 2)                             │
 │  Host ports: 80 app · 30300 Grafana · 30090 Prometheus · 30093 Alertmanager         │
 └──────────────────────────────────────────────────────────────────────────────────────┘
```

## Repository layout

```
terraform/            Resource group, VNet/subnet, NSG (your IP only), static public IP, VM, auto-shutdown, optional budget
bootstrap/            cloud-init custom_data: installs Docker, kind, kubectl, Helm on first boot
cluster/              kind cluster config (1 control plane + 2 workers, host port mappings)
monitoring/           kube-prometheus-stack Helm values
apps/gratitude/       GratitudeApp manifests adapted for kind (kustomize)
scripts/              VM-side setup scripts + vm.sh (start/stop/ssh from the laptop)
docs/screenshots/     evidence for the submission
```

---

## Day 1: provision the lab and deploy the monitoring stack

### 0. Prerequisites (laptop, Git Bash)

```bash
az login                                    # opens the browser
az account show --query "{name:name, id:id}" -o table
terraform -version                          # Terraform >= 1.6
az vm list-usage -l centralindia --query "[?contains(name.value,'BasV2') || name.value=='cores'].{name:name.localizedValue, used:currentValue, limit:limit}" -o table
```
The last command shows your vCPU quota. You need at least **4** free in *Total Regional vCPUs* and in the *Standard BASv2 Family* row. If BASv2 shows a limit of 0, set `vm_size = "Standard_B4ms"` or `"Standard_D4as_v5"` in `terraform.tfvars`.

### 1. Create the VM (laptop)

```bash
git clone https://github.com/Sadik247/Kubernetes-health-checker_AZ.git
cd Kubernetes-health-checker_AZ/terraform
cp terraform.tfvars.example terraform.tfvars
# edit terraform.tfvars: put your subscription_id (az account show --query id -o tsv)
terraform init
terraform validate
terraform plan
terraform apply                              # type yes
terraform output
```
Terraform detects your public IP automatically and opens the ports only to that IP. If your IP changes (Wi-Fi reconnects, a different network), run `terraform apply` again to update the NSG.

### 2. Log in and wait for the bootstrap (about 3–5 minutes after apply)

```bash
cd ..                                   # repo root
scripts/vm.sh ssh
# on the VM:
sudo tail -f /var/log/k8s-hc-bootstrap.log     # wait for "Bootstrap finished", then Ctrl+C
exit                                           # log out and back in so the docker group applies
```

### 3. Build the cluster and the stack (on the VM)

```bash
git clone https://github.com/Sadik247/Kubernetes-health-checker_AZ.git
cd Kubernetes-health-checker_AZ
scripts/01-create-cluster.sh         # kind (3 nodes), metrics-server, ingress-nginx  (~4 min)
scripts/02-install-monitoring.sh     # Prometheus, Alertmanager, Grafana             (~5 min)
scripts/03-deploy-app.sh             # GratitudeApp                                   (~3 min)
scripts/status.sh
```

### 4. Verify in the browser

| What | URL | Notes |
|---|---|---|
| GratitudeApp | `http://<public_ip>` | |
| Grafana | `http://<public_ip>:30300` | User `admin`. Get the password with `kubectl -n monitoring get secret grafana-admin -o jsonpath='{.data.admin-password}' \| base64 -d` |
| Prometheus | `http://<public_ip>:30090` | Status → Targets should be mostly UP |
| Alertmanager | `http://<public_ip>:30093` | |

Screenshots for Day 1 (save in `docs/screenshots/`):
1. `kubectl get nodes -o wide` (3 nodes Ready)
2. `kubectl get pods -A`
3. Grafana → Dashboards → *Kubernetes / Compute Resources / Cluster*
4. Prometheus → Status → Targets
5. GratitudeApp home page

### 5. End of day: stop the VM (laptop)

```bash
scripts/vm.sh stop        # deallocates: compute billing stops
```
The VM also shuts itself down every day at 23:00 IST in case you forget.
Next day: run `scripts/vm.sh start`, then `scripts/vm.sh ssh`, then `cd Kubernetes-health-checker_AZ && git pull && scripts/00-resume.sh`.

---

## Cost optimization

| Decision | Effect |
|---|---|
| One VM running a 3-node **kind** cluster instead of AKS for development | No separate node pool VMs or load balancers for day-to-day work |
| `Standard_B4as_v2` (AMD, burstable, 4 vCPU / 16 GiB) | The cluster is idle most of the time, which suits burstable pricing. Cheaper than the general-purpose D-series with the same memory |
| **Deallocate** when not working (`scripts/vm.sh stop`) | Compute billing stops. Only the 64 GB Standard SSD and the static IP are billed |
| **Daily auto-shutdown at 23:00 IST** (DevTest schedule) | No overnight charges if you forget to stop the VM |
| Standard SSD (not Premium) | Cheaper disk, enough for a lab |
| No NAT gateway, no load balancer | The VM uses its own public IP. One NSG restricted to your IP |
| Prometheus retention 3 days / 4 GB, resource limits on every pod | Keeps the cluster within one VM |
| Optional subscription budget (`budget_email`) | Email at 80% and 100% of the monthly budget |
| `terraform destroy` after grading | Deletes the whole resource group |
| AKS used only for a short node-autoscaling demo (Day 3), then deleted | Pay for that capability for an hour or two, not for days |

---

## Troubleshooting (Day 1)

| Symptom | Fix |
|---|---|
| `subscription ID could not be determined` | Set `subscription_id` in `terraform.tfvars` (`az account show --query id -o tsv`). |
| `QuotaExceeded` / `SkuNotAvailable` on the VM | Change `vm_size` to `Standard_B4ms` or `Standard_D4as_v5`, or try `location = "southindia"`. Check quota with `az vm list-usage -l centralindia -o table`. |
| `MissingSubscriptionRegistration` for `Microsoft.DevTestLab` | Run `az provider register --namespace Microsoft.DevTestLab`, wait a minute, then `terraform apply` again. Or set `auto_shutdown_time = ""`. |
| SSH times out | Your public IP changed. Re-run `terraform apply`. Also check `scripts/vm.sh status` shows `VM running`. |
| `docker: permission denied` on the VM | Log out and back in after the bootstrap, so the `docker` group applies. |
| `kind`/`helm` not found | The bootstrap is still running: `sudo tail -f /var/log/k8s-hc-bootstrap.log`. Cloud-init's own log: `/var/log/cloud-init-output.log`. |
| Nodes not back after a VM restart | `scripts/00-resume.sh`. If the cluster is broken, recreate it with `kind delete cluster --name hc` and re-run scripts 01–03. |
| App page shows 503 | `kubectl -n gratitude get pods`. If `client` is not Ready, the image may listen on port 80: change `3000` to `80` for `containerPort`, the probe and `targetPort` in `apps/gratitude/frontend.yaml`, then re-run `scripts/03-deploy-app.sh`. |
| AI features / file upload fail | Expected: they need an OpenAI key and the original author's S3 bucket. All other features work. |

---

## Roadmap

- [x] **Day 1:** Terraform VM, kind cluster, Prometheus / Alertmanager / Grafana, GratitudeApp *(Sprint 1, start of Sprint 2)*
- [ ] **Day 2:** Python health checker and auto-healer, RBAC, audit log, healer metrics, alert rules by severity, Gmail + Slack, HPA, failure tests *(Sprints 2, 3, 5, part of 4)*
- [ ] **Day 3:** Grafana dashboards, AKS Cluster Autoscaler demo, final documentation and screenshots *(Sprints 4, 6)*
