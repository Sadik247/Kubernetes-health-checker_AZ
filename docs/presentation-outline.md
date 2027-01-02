# Presentation and viva outline

About a 15-minute talk plus a 10-minute live demo. Evaluation weights: Implementation 75%, Documentation 15%, Cost optimization 10%.

## 1. Problem (1 min)
Small DevOps teams spend time noticing and fixing the same Kubernetes failures by hand: crash-looping pods, dead pods
cluttering the cluster, and nodes that go down. The goal is to detect these automatically, fix the safe ones, tell the
team about everything, and show it all on a dashboard.

## 2. Architecture (2 min) — README "Architecture"
- One Azure VM (Terraform) running a 3-node **kind** cluster; GratitudeApp (9 microservices + Postgres) as the workload.
- **Healer** (Python, Kubernetes API) in its own namespace on the control-plane node, with least-privilege RBAC.
- **Prometheus / Alertmanager / Grafana** (kube-prometheus-stack), **Slack** notifications.
- **HPA + Descheduler** for scaling and balancing. **AKS + Cluster Autoscaler** for node autoscaling (short demo).

## 3. How the healer decides (3 min) — docs/healer.md
- Loop every 30 s: observe → classify (pure, unit-tested functions) → policy → act → audit → notify.
- Decision table: restart crash loops, clean Failed/Evicted pods, cordon and drain dead workers, uncordon recovered
  nodes. It **only alerts** when a restart cannot help (bad image, unschedulable, readiness failing, control plane down).
- **Safety guards:** dry-run, cooldown, max 3 heals then escalate (hands-off until resolved), action budget per cycle,
  excluded system namespaces, single replica, runs on the control plane.
- **Traceability:** JSON audit log (file + pod log), Kubernetes Events, Prometheus metrics, status page, Grafana table.

## 4. Live demo (10 min)
1. Grafana **Cluster Health**: everything green.
2. `chaos/01-crashloop.sh`: Slack "Auto-healed CrashLoopBackOff 1/3" → escalation after 3 → "Manual intervention needed".
3. `chaos/04-node-failure.sh`: node NotReady → cordon and move → Slack critical → `--restore` → uncordon + resolved.
4. `chaos/07-rebalance.sh`: pods spread back over both workers.
5. `chaos/05-load-test.sh 3`: HPA scales 1 → 4 (Grafana HPA panel).
6. Grafana **Auto-Healing**: actions over time and the audit log.
7. Screenshots of the AKS Cluster Autoscaler run (nodes 1 → 3 → 1). The cluster itself was destroyed to save cost.

## 5. Alerting (1 min)
15 rules at three severities. Critical and warning go to Slack (repeated every 1 h / 4 h); info goes to the dashboards only.
Inhibition rules suppress duplicates (a critical alert hides its warning; a down node hides the pod alerts for it).

## 6. Cost optimization (1 min) — README "Cost optimization"
kind on one VM instead of a managed cluster for development; burstable AMD size; deallocate plus daily auto-shutdown;
no NAT or load balancer; AKS only for about an hour on the Free tier; HPA / autoscaler / descheduler keep capacity matched to load.

## 7. Limitations and next steps (1 min)
- Pods on node-local volumes (Postgres) cannot be moved: use replicated storage or a managed database.
- kind nodes share one VM, so node CPU/memory percentages are of the VM, not real separate machines.
- Single healer replica: add leader election for high availability.
- Next: Loki for logs, healer actions as a Kubernetes operator/CRD, PodDisruptionBudgets, and self-healing of the app's
  own configuration drift (GitOps with Argo CD).

## Likely viva questions
| Question | Short answer |
|---|---|
| Why not just rely on Kubernetes restarts? | The kubelet restarts containers with growing back-off but never replaces the pod, never cleans up Failed/Evicted pods, and never moves pods off a dead node quickly. The healer does these, with limits, and tells people. |
| What stops the healer making things worse? | Cooldown, max heals then escalation, a per-cycle budget, dry-run, excluded namespaces, narrow RBAC. |
| Why force-delete pods on a dead node? | The kubelet is gone, so a graceful delete never completes and pods hang in Terminating. Grace 0 lets the controllers recreate them elsewhere right away. |
| Why run the healer on the control-plane node? | So it survives the worker failures it has to fix. |
| How do you know it works? | 40 unit tests (decision logic, policy, notifications, full cycle against a fake API) plus the chaos tests with screenshots. |
| Go vs Python? | Python with the official client was faster to build and test. The loop is I/O-bound, and one cycle takes well under a second. |
| Why kind and not AKS for everything? | Cost: one VM for development and testing; AKS only for the part kind cannot do (adding machines). |
