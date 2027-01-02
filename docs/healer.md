# Health checker and auto-healer: design

The healer is a small Python service (`healer/`) that runs inside the cluster. Every 30 seconds it:

1. **Observes** nodes, pods and node CPU/memory usage through the Kubernetes API and metrics-server.
2. **Decides** what is wrong using pure functions in `healer/checks.py` (unit-tested without a cluster).
3. **Acts** within safety guards (`healer/policy.py`): cooldown, an action budget, and escalation.
4. **Records** every decision: a JSON audit line, a Kubernetes Event on the object, and Prometheus metrics.
5. **Notifies** by Gmail and/or Slack: healing actions (info), problems it cannot fix (warning), escalations (critical).

```
            ┌────────────── every 30 s ──────────────┐
            ▼                                         │
  Kubernetes API ──► checks.py ──► policy.py ──► actions.py ──► audit.jsonl / Events / metrics
  metrics-server     (what is      (cooldown,     (delete pod,        │
                      wrong?)       budget,        cordon, drain,     ├──► Prometheus ──► Grafana
                                    escalate)      uncordon)          └──► Gmail / Slack
```

## What it detects and what it does

| Problem | Detected by | Healer action | Severity |
|---|---|---|---|
| Container in **CrashLoopBackOff** with ≥ 3 restarts | container status | Restart the pod (delete it; the controller creates a fresh one) | warning |
| Same, with last exit **OOMKilled** | last terminated reason | Restart + hint "memory limit too low?" | warning |
| **Evicted** pod | phase Failed + reason `Evicted` or `DisruptionTarget` condition | Delete the dead pod (cleanup) | info |
| **Failed** pod (not part of a Job) | phase Failed | Delete the dead pod (cleanup) | info |
| **ImagePullBackOff / ErrImagePull** / config errors | waiting reason | Notify only: a restart cannot fix a wrong image | warning |
| Pod **Unschedulable** > 5 min | PodScheduled condition | Notify only (needs capacity or a spec change) | warning |
| Pod Running but **not Ready** > 5 min | Ready condition | Notify only (application problem) | warning |
| Worker node **NotReady** > 60 s | Ready condition | **Cordon** + force-move its pods to healthy nodes | critical |
| Worker still NotReady after it was drained (no pods left) | cordon annotation + no movable pods | Notify only (critical, repeated every 10 min): the machine needs a person | critical |
| Control-plane node NotReady | Ready condition + role label | Notify only (never drained automatically) | critical |
| Node recovered after the healer cordoned it | annotation `healer.k8s-hc.io/cordoned` | **Uncordon** | info |
| Memory / Disk / PID pressure | node conditions | Notify | warning |
| Node CPU or memory ≥ 85% | metrics-server | Notify (the HPAs scale the workloads) | warning |

### Why pods on a dead node are force-deleted
When a node dies, its kubelet cannot confirm that pods have stopped, so a normal eviction leaves them stuck in
`Terminating` for minutes. The healer deletes them with grace period 0, so their Deployments recreate them on a
healthy node straight away. DaemonSet and static pods are skipped. Pods using a **node-local volume** (Postgres
here, on local-path storage) cannot move. They show up as Unschedulable, and the healer sends an alert.

## Safety guards

| Guard | Default | Why |
|---|---|---|
| `DRY_RUN` | false | `true` = report and notify only; useful for the first run on a new cluster |
| Cooldown per workload | 120 s | Gives a restarted pod time to prove itself |
| Max heals per workload | 3 per 30 min | After that the healer **escalates**: one critical notification, metric `healer_manual_intervention_required=1`, alert `HealerManualInterventionRequired`, and it stops touching that workload **until the problem is gone** (then a *Resolved* message) |
| Action budget | 5 per cycle | Limits the damage if something cluster-wide goes wrong |
| Excluded namespaces | kube-system, monitoring, healer, ingress-nginx… | Never touch the platform itself |
| Single replica, `Recreate` strategy | 1 | Two healers must never act at the same time |
| Runs on the control-plane node | toleration + nodeSelector | Survives the worker failures it has to fix |
| RBAC | read cluster, delete pods, patch nodes, create events | Cannot edit Deployments, Secrets or anything else |

## Where to look

| What | Where |
|---|---|
| Status page (nodes, current issues, audit log) | `http://<vm-ip>:30800` |
| JSON API | `/api/status`, `/api/actions?limit=100` |
| Audit log in the pod log | `kubectl -n healer logs deploy/k8s-health-checker \| grep AUDIT` |
| Audit file (persists across restarts) | `/var/lib/k8s-health-checker/audit.jsonl` on the control-plane node |
| Kubernetes events | `kubectl get events -A --field-selector source=k8s-health-checker` (or `kubectl describe pod/node`) |
| Metrics | `healer_actions_total`, `healer_issues`, `healer_escalations_total`, `healer_manual_intervention_required`, `healer_node_ready`, `healer_node_cpu_percent`, `healer_node_memory_percent`, `healer_check_duration_seconds`, `healer_notifications_total` |

## Alerting (Prometheus → Alertmanager → Gmail / Slack)

Project rules (`monitoring/alert-rules.yaml`) carry the label `project=k8s-health-checker`. Only these are sent out:

| Severity | Rules | Sent to | Repeat |
|---|---|---|---|
| **critical** | HealerDown, HealerManualInterventionRequired, NodeNotReady, DeploymentUnavailable | Slack (+ Gmail if configured) | every 1 h |
| **warning** | PodCrashLooping, PodOOMKilled, ImagePullFailing, PodNotReadyTooLong, NodeHighCPU, NodeHighMemory, NodeDiskAlmostFull, HPAMaxedOut, HealerCycleStale, HealerFrequentHealing | Slack (+ Gmail if configured) | every 4 h |
| **info** | HealerActionTaken | Alertmanager UI / Grafana only | none |

A critical alert silences the warning with the same name and namespace, and `NodeNotReady` silences pod alerts while
a node is down. The chart's own default rules stay visible in the Alertmanager UI but are not emailed, to avoid noise.

On top of Alertmanager, the healer itself sends a message for **each action it takes** and for each escalation,
so the team knows what was changed automatically.

## Configuration

All settings are in `deploy/healer/configmap.yaml`. After editing, run
`kubectl apply -k deploy/healer && kubectl -n healer rollout restart deploy/k8s-health-checker`.
Notification credentials live only in the `healer-notify` and `alertmanager-notify` Secrets, created by
`scripts/05-configure-alerts.sh`.

## Tests

```bash
cd healer
pip install -r requirements.txt pytest
python -m pytest -q        # 35 tests: checks, policy, notifications, full cycle with a fake API
```
