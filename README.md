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
| Health checker / auto-healer | Python + Kubernetes API, containerised with Docker, RBAC, audit log, Prometheus metrics |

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
 │   ns healer      : health checker + auto-healer (control-plane node), status :30800 │
 │  Host ports: 80 app · 30300 Grafana · 30090 Prometheus · 30093 Alertmanager         │
 └──────────────────────────────────────────────────────────────────────────────────────┘
```

## Repository layout

```
terraform-aks/        short-lived AKS cluster with Cluster Autoscaler (node-autoscaling demo)
terraform/            Resource group, VNet/subnet, NSG (your IP only), static public IP, VM, auto-shutdown, optional budget
bootstrap/            cloud-init custom_data: installs Docker, kind, kubectl, Helm on first boot
cluster/              kind config, ingress-nginx pinning patch, descheduler values (rebalancing)
apps/gratitude/       GratitudeApp manifests adapted for kind (kustomize) + HPAs
healer/               Python health checker / auto-healer: code, Dockerfile, unit tests
deploy/healer/        healer manifests: RBAC, ConfigMap, Deployment, Service, ServiceMonitor
monitoring/           kube-prometheus-stack values, alert-rules.yaml (severity levels), Alertmanager routing renderer
monitoring/dashboards Grafana dashboards (Cluster Health, Auto-Healing) + generator
chaos/                failure tests: crash loop, OOM, failed/evicted pods, node failure, load, bad image
scripts/              VM-side setup scripts + vm.sh (start/stop/ssh from the laptop)
docs/healer.md        healer design, decision table, safety guards, alerting
docs/screenshots/     evidence for the submission
```

---

## Part 1: lab infrastructure and monitoring stack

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

Screenshots (save in `docs/screenshots/`):

| File | What to capture |
|---|---|
| `01-terraform-apply.png` | End of `terraform apply` with the outputs (public IP, URLs) |
| `02-azure-resource-group.png` | Azure Portal → resource group `rg-k8s-health-checker` with all resources |
| `03-nodes.png` | `kubectl get nodes -o wide`: 3 nodes Ready |
| `04-pods-all.png` | `kubectl get pods -A`: everything Running |
| `05-status-script.png` | `scripts/status.sh` output |
| `06-gratitude-app.png` | GratitudeApp home page at `http://<public_ip>` |
| `07-grafana-cluster.png` | Grafana → Dashboards → *Kubernetes / Compute Resources / Cluster* |
| `08-grafana-nodes.png` | Grafana → *Node Exporter / Nodes* |
| `09-prometheus-targets.png` | Prometheus → Status → Targets (mostly UP) |
| `10-alertmanager.png` | Alertmanager home page |

### 5. When you stop working: stop the VM (laptop)

```bash
scripts/vm.sh stop        # deallocates: compute billing stops
```
The VM also shuts itself down every day at 23:00 IST in case you forget.
Next time: run `scripts/vm.sh start`, then `scripts/vm.sh ssh`, then `cd Kubernetes-health-checker_AZ && git pull && scripts/00-resume.sh`.
---

## Part 2: health checker, auto-healing and alerts

Design details are in [docs/healer.md](docs/healer.md).

### 1. Prepare notifications (laptop / browser, about 10 minutes, one time)

**Slack** (recommended) and/or **Gmail**. At least one is needed.

**Gmail App Password** (optional), used to send alert emails:
1. Turn on 2-Step Verification: Google Account → Security → *2-Step Verification*.
2. Open https://myaccount.google.com/apppasswords, create an app password named `k8s-health-checker`, and copy the 16 letters.

**Slack incoming webhook:**
1. Create a free workspace at https://slack.com/get-started#/createnew and a channel such as `#k8s-alerts`.
2. Go to https://api.slack.com/apps → *Create New App* → *From scratch* → *Incoming Webhooks* → turn it on → *Add New Webhook to Workspace* → choose `#k8s-alerts` → copy the `https://hooks.slack.com/services/...` URL.

### 2. Deploy the healer (on the VM)

```bash
cd ~/Kubernetes-health-checker_AZ && git pull
scripts/04-deploy-healer.sh          # build image, load into kind, deploy, alert rules, HPAs (~3 min)
scripts/05-configure-alerts.sh       # asks for the Slack webhook and (optionally) Gmail; Enter skips a channel
```
Within a minute you should receive a **"Health checker started"** message in Slack (and email, if configured).
Open the status page at `http://<public_ip>:30800`.

### 3. Failure tests (on the VM)

Run one test at a time and watch the healer: use the status page, or `kubectl -n healer logs -f deploy/k8s-health-checker | grep AUDIT`.

| # | Command | What happens | Expected healer / alert behaviour |
|---|---|---|---|
| 1 | `chaos/01-crashloop.sh` | Container exits with code 1 | Restarts the pod after 3 restarts (up to 3 times), then **escalates**: critical email + `HealerManualInterventionRequired` |
| 2 | `chaos/02-oomkill.sh` | Container exceeds a 32 Mi limit | `PodOOMKilled` warning; restart with hint *memory limit too low?* |
| 3 | `chaos/03-failed-and-evicted.sh` | Failed pod + pod evicted for disk use | Both deleted (kinds `FailedPod`, `Evicted`) |
| 4 | `chaos/04-node-failure.sh` | Worker node container stopped | `NodeNotReady` critical; after 60 s node **cordoned** and its pods moved to the other worker. Then `chaos/04-node-failure.sh --restore`: node **uncordoned** |
| 5 | `chaos/05-load-test.sh 6` | 10 load generators for 6 min | `kubectl -n gratitude get hpa -w` shows scaling up to 4 replicas, then back down |
| 6 | `chaos/06-bad-image.sh` | Image does not exist | **No restart** (cannot help); one warning notification, `ImagePullFailing` after 3 min |
| – | `chaos/cleanup.sh` | Removes all tests, restores nodes | |

Screenshots (save in `docs/screenshots/`):

| File | What to capture |
|---|---|
| `11-healer-pod.png` | `kubectl -n healer get pods -o wide` (running on the control-plane node) |
| `12-healer-status-page.png` | Status page `http://<public_ip>:30800` with issues and audit log |
| `13-healer-started-email.png` | "Health checker started" email / Slack message |
| `14-crashloop-audit.png` | `kubectl -n healer logs deploy/k8s-health-checker \| grep AUDIT` during test 1 (heal, heal, heal, escalate) |
| `15-escalation-email.png` | "Manual intervention needed" email / Slack message |
| `16-evicted-cleanup.png` | Test 3: pods deleted by the healer (audit lines) |
| `17-node-failure.png` | Test 4: `kubectl get nodes` (NotReady, SchedulingDisabled) and pods moved (`kubectl get pods -o wide`) |
| `18-node-recovered.png` | After `--restore`: node uncordoned (audit `NodeRecovered`) |
| `19-hpa-scaling.png` | Test 5: `kubectl -n gratitude get hpa` with more than 1 replica |
| `20-alertmanager-alerts.png` | Alertmanager UI with firing alerts grouped by severity |
| `21-prometheus-rules.png` | Prometheus → Alerts, showing the project rules |

---

## Part 3: dashboards, scaling and balancing

### 1. Grafana dashboards (VM)

```bash
cd ~/Kubernetes-health-checker_AZ && git pull
scripts/04-deploy-healer.sh          # healer 0.1.2 (no repeated drains of an already-drained node)
scripts/06-install-dashboards.sh     # Infinity plugin, Healer API data source, 2 dashboards (~3 min)
```
Grafana → Dashboards → folder **K8s Health Checker**:

| Dashboard | Shows |
|---|---|
| **Cluster Health** | Nodes Ready, open / critical issues, "needs a person", firing alerts · node readiness timeline · node CPU / memory · pods by phase · restarts · deployments · HPA replicas · **alert history** timeline · alerts firing now |
| **Auto-Healing** | Healing actions, escalations and notifications in the selected range · actions by type and namespace over time · check-loop health · action totals · **audit log** table (live from the healer API) |

Tip: run `chaos/01-crashloop.sh` or `chaos/04-node-failure.sh` again to fill the charts, and set the time range to *Last 6 hours*.

### 2. Resource balancing (VM)

```bash
scripts/07-install-descheduler.sh    # spread constraints on the APIs + Descheduler CronJob (every 5 min)
chaos/04-node-failure.sh             # all pods move to one worker ...
chaos/04-node-failure.sh --restore   # ... node comes back empty
chaos/07-rebalance.sh                # descheduler spreads pods again: "before" vs "after" per node
```
The autoscaled APIs use `topologySpreadConstraints`, so new replicas land on different nodes. The
[Descheduler](https://github.com/kubernetes-sigs/descheduler) evicts duplicates and pods on over-used nodes in the `gratitude`
namespace, so the scheduler places them on the under-used node. Pods with volumes (Postgres) are never moved.

### 3. Node autoscaling on AKS (laptop, about 1 hour, then deleted)

kind cannot add machines, so node autoscaling is shown on a short-lived AKS cluster (Free tier control plane,
`Standard_B2as_v2` nodes, Cluster Autoscaler min 1 / max 3, fast scale-down settings).
Stop the lab VM first (`scripts/vm.sh stop`): a deallocated VM frees its 4 vCPUs of quota.

```bash
cp terraform-aks/terraform.tfvars.example terraform-aks/terraform.tfvars   # put your subscription_id
scripts/aks-autoscaling-demo.sh up           # ~6-8 min, 1 node
scripts/aks-autoscaling-demo.sh scale-up     # 10 pods x 500m CPU -> Pending -> nodes 1 -> 3
kubectl --context aks-demo get nodes -w      # watch nodes being added (~3-5 min)
scripts/aks-autoscaling-demo.sh status       # autoscaler status + events
scripts/aks-autoscaling-demo.sh scale-down   # load removed -> nodes 3 -> 1 (~3-6 min)
scripts/aks-autoscaling-demo.sh down         # terraform destroy, stop paying
```

### Screenshots (save in `docs/screenshots/`)

| File | What to capture |
|---|---|
| `24-grafana-cluster-health.png` | Cluster Health dashboard (after a test, with the alert history filled) |
| `25-grafana-auto-healing.png` | Auto-Healing dashboard: actions over time |
| `26-grafana-audit-log.png` | Auto-Healing: audit log table |
| `27-rebalance.png` | `chaos/07-rebalance.sh` output: pods per node before / after |
| `28-aks-pending.png` | AKS: `inflate` pods Pending right after scale-up |
| `29-aks-scaled-up.png` | AKS: `kubectl get nodes`, 3 nodes, and autoscaler events |
| `30-aks-scaled-down.png` | AKS: back to 1 node after scale-down |
| `31-aks-destroyed.png` | `terraform destroy` complete |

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
| AKS used only for a short node-autoscaling demo, then deleted | Free-tier control plane, small B-series nodes, about an hour of use, then `terraform destroy` |
| Cluster Autoscaler with fast scale-down (2 min) | Extra nodes exist only while pods need them |
| HPAs (min 1 replica) + Descheduler | Capacity follows load; no idle replicas; balanced nodes postpone the need for a bigger VM |

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `subscription ID could not be determined` | Set `subscription_id` in `terraform.tfvars` (`az account show --query id -o tsv`). |
| `QuotaExceeded` / `SkuNotAvailable` on the VM | Change `vm_size` to `Standard_B4ms` or `Standard_D4as_v5`, or try `location = "southindia"`. Check quota with `az vm list-usage -l centralindia -o table`. |
| `MissingSubscriptionRegistration` for `Microsoft.DevTestLab` | Run `az provider register --namespace Microsoft.DevTestLab`, wait a minute, then `terraform apply` again. Or set `auto_shutdown_time = ""`. |
| SSH times out | Your public IP changed. Re-run `terraform apply`. Also check `scripts/vm.sh status` shows `VM running`. |
| `docker: permission denied` on the VM | Log out and back in after the bootstrap, so the `docker` group applies. |
| `kind`/`helm` not found | The bootstrap is still running: `sudo tail -f /var/log/k8s-hc-bootstrap.log`. Cloud-init's own log: `/var/log/cloud-init-output.log`. |
| Nodes not back after a VM restart | `scripts/00-resume.sh`. If the cluster is broken, recreate it with `kind delete cluster --name hc` and re-run scripts 01–03. |
| App: `refused to connect` on port 80 | The ingress controller is not on the control-plane node. Run `scripts/01-create-cluster.sh` again (it pins it there) and check with `kubectl -n ingress-nginx get pods -o wide`. |
| App page shows 503 | `kubectl -n gratitude get pods`. If `client` is not Ready, the image may listen on port 80: change `3000` to `80` for `containerPort`, the probe and `targetPort` in `apps/gratitude/frontend.yaml`, then re-run `scripts/03-deploy-app.sh`. |
| AI features / file upload fail | Expected: they need an OpenAI key and the original author's S3 bucket. All other features work. |
| Healer pod `ErrImageNeverPull` / `ImagePullBackOff` | The image was not loaded into kind. Re-run `scripts/04-deploy-healer.sh`. |
| No email arrives | Check `kubectl -n healer logs deploy/k8s-health-checker \| grep -i notif`. Gmail needs an **App Password** (2-Step Verification on). Check the Spam folder. Re-run `scripts/05-configure-alerts.sh`. |
| Alertmanager pod not starting after 05 | `kubectl -n monitoring logs alertmanager-kps-alertmanager-0 -c alertmanager`. Usually a config error: re-run `05` |
| Audit log panel in Grafana is empty / error | The Infinity plugin downloads when Grafana starts: `kubectl -n monitoring logs deploy/kps-grafana -c grafana \| grep -i plugin`. Re-run `scripts/06-install-dashboards.sh`. |
| `chaos/07-rebalance.sh` shows no change | Nodes are already balanced (nothing to move), or only Postgres is uneven (never moved). Run it right after test 4 `--restore`. |
| AKS `QuotaExceeded` | Stop the lab VM first (`scripts/vm.sh stop`), or set `max_nodes = 2` in `terraform-aks/terraform.tfvars`. |
| Healer never acts | Check `DRY_RUN` in `deploy/healer/configmap.yaml` and that the namespace is not excluded |

---

## Project status (by sprint)

- [x] **Sprint 1, setup and cluster access:** Terraform VM, kind cluster, API access, Prometheus stack, GratitudeApp
- [x] **Sprint 2, health monitoring:** node and pod checks in the healer, Prometheus metrics, Grafana, first alert rules
- [x] **Sprint 3, pod self-healing:** restart crash loops, clean up Failed / Evicted pods, move pods off dead nodes, audit log
- [x] **Sprint 4, scaling and balancing:** HPAs, Descheduler + topology spread, node autoscaling on AKS (Cluster Autoscaler)
- [x] **Sprint 5, alerting:** severity levels, Alertmanager to Slack (Gmail optional), healer notifications, alert docs
- [x] **Sprint 6, dashboard and docs:** Grafana dashboards for health, healing actions, alert history and audit log; documentation

See [docs/presentation-outline.md](docs/presentation-outline.md) for the demo and viva outline.
