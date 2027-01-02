"""Main loop: observe -> decide -> act -> record -> notify, every CHECK_INTERVAL_SECONDS."""
from __future__ import annotations

import logging
import signal
import threading
import time
from collections import Counter as Tally
from datetime import datetime, timezone

from kubernetes import client, config as kconfig
from kubernetes.client.rest import ApiException

from . import __version__, metrics
from .actions import K8sActions
from .audit import AuditLog
from .checks import (ALERT, CORDON_DRAIN, DELETE_POD, FORCE_DELETE, RESTART_POD, UNCORDON, Issue,
                     classify_node, classify_pod, is_daemonset_or_mirror, node_ready_condition, parse_cpu, parse_memory)
from .config import Config
from .notify import Notifier
from .policy import HealPolicy
from .server import start_server

log = logging.getLogger("healer")

SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}


class Healer:
    def __init__(self, cfg: Config, core: client.CoreV1Api, custom: client.CustomObjectsApi | None = None):
        self.cfg = cfg
        self.core = core
        self.custom = custom
        self.actions = K8sActions(core, dry_run=cfg.dry_run)
        self.policy = HealPolicy(cfg.action_cooldown_seconds, cfg.max_heals_per_workload, cfg.heal_window_seconds)
        self.audit = AuditLog(cfg.audit_log_path)
        self.notifier = Notifier(cfg)
        self.ready = False
        self.started = time.time()
        self.last_cycle_ts: float | None = None
        self._status: dict = {"nodes": [], "issues": []}
        self._alerted: dict[str, float] = {}
        self._escalated: dict[str, tuple[str, str, str]] = {}
        self._lock = threading.Lock()
        metrics.DRY_RUN.set(1 if cfg.dry_run else 0)

    # ------------------------------------------------------------------ status
    def healthy(self) -> bool:
        limit = 3 * self.cfg.check_interval + 60
        if self.last_cycle_ts is None:
            return time.time() - self.started < 180
        return time.time() - self.last_cycle_ts < limit

    def status(self) -> dict:
        with self._lock:
            s = dict(self._status)
        s.update(cluster=self.cfg.cluster_name, dry_run=self.cfg.dry_run, version=__version__,
                 channels=self.notifier.channels,
                 last_cycle=(datetime.fromtimestamp(self.last_cycle_ts, timezone.utc).isoformat(timespec="seconds")
                             if self.last_cycle_ts else "not yet"),
                 escalated=[{"key": k, "kind": v[0], "namespace": v[1], "workload": v[2]}
                            for k, v in self._escalated.items()])
        s.setdefault("pods_watched", 0)
        return s

    # ------------------------------------------------------------------ observe
    def _node_usage(self, nodes) -> dict[str, tuple[float, float]]:
        """CPU / memory % of allocatable per node, from metrics-server. Empty if unavailable."""
        if self.custom is None:
            return {}
        try:
            items = self.custom.list_cluster_custom_object("metrics.k8s.io", "v1beta1", "nodes")["items"]
        except Exception as e:  # noqa: BLE001 - metrics-server may still be starting
            log.debug("node metrics unavailable: %s", e)
            return {}
        alloc = {n.metadata.name: n.status.allocatable or {} for n in nodes}
        out = {}
        for m in items:
            name = m["metadata"]["name"]
            a = alloc.get(name)
            if not a:
                continue
            cpu = 100 * parse_cpu(m["usage"]["cpu"]) / max(parse_cpu(a.get("cpu", "1")), 1e-9)
            mem = 100 * parse_memory(m["usage"]["memory"]) / max(parse_memory(a.get("memory", "1")), 1)
            out[name] = (round(cpu, 1), round(mem, 1))
        return out

    def observe(self) -> tuple[list, list, list[Issue], dict]:
        nodes = self.core.list_node().items
        pods = self.core.list_pod_for_all_namespaces().items
        issues: list[Issue] = []
        movable: dict[str, int] = {}
        for p in pods:
            node = p.spec.node_name if p.spec else None
            if node and not is_daemonset_or_mirror(p):
                movable[node] = movable.get(node, 0) + 1
        for n in nodes:
            issues += classify_node(n, self.cfg, movable_pods=movable.get(n.metadata.name, 0))
        usage = self._node_usage(nodes)
        for node, (cpu, mem) in usage.items():
            if cpu >= self.cfg.node_cpu_alert_percent:
                issues.append(Issue("NodeHighCPU", "warning", ALERT, f"CPU at {cpu}% of allocatable",
                                    name=node, workload=f"Node/{node}", node=node))
            if mem >= self.cfg.node_memory_alert_percent:
                issues.append(Issue("NodeHighMemory", "warning", ALERT, f"Memory at {mem}% of allocatable",
                                    name=node, workload=f"Node/{node}", node=node))
        watched = [p for p in pods if self.cfg.watches(p.metadata.namespace)]
        for p in watched:
            issues += classify_pod(p, self.cfg)
        issues.sort(key=lambda i: SEVERITY_ORDER.get(i.severity, 9))
        return nodes, watched, issues, usage

    # ------------------------------------------------------------------ act
    def _audit(self, issue: Issue, decision: str, result: str = "", **extra) -> None:
        self.audit.write(decision=decision, action=issue.action, kind=issue.kind, severity=issue.severity,
                         namespace=issue.namespace, target=issue.workload or issue.name, pod=issue.name,
                         node=issue.node, result=result, detail=issue.detail, dry_run=self.cfg.dry_run, **extra)

    def _alert_once(self, issue: Issue) -> None:
        now = time.monotonic()
        last = self._alerted.get(issue.key)
        if last is not None and now - last < self.cfg.notify_dedup_seconds:
            return
        self._alerted[issue.key] = now
        self._audit(issue, "alert", "notified" if self.notifier.channels else "logged")
        self.notifier.send(issue.severity, f"{issue.kind}: {issue.namespace + '/' if issue.namespace else ''}"
                           f"{issue.workload or issue.name}", issue.detail, key=issue.key)

    def _escalate(self, issue: Issue) -> None:
        n = self.cfg.max_heals_per_workload
        self._escalated[issue.key] = (issue.kind, issue.namespace, issue.workload or issue.name)
        metrics.ESCALATIONS.labels(issue.kind, issue.namespace).inc()
        self._audit(issue, "escalate", "manual-intervention-required",
                    note=f"healed {n} times in {self.cfg.heal_window_seconds // 60} min without lasting effect")
        self.actions.record_event(issue.workload.split("/")[0] if "/" in issue.workload else "Pod",
                                  issue.namespace, issue.workload.split("/")[-1] or issue.name,
                                  "HealerEscalated", f"{issue.kind}: auto-healing stopped after {n} attempts. "
                                  f"Manual intervention required. {issue.detail}", "Warning")
        self.notifier.send("critical", f"Manual intervention needed - {issue.kind}: "
                           f"{issue.namespace + '/' if issue.namespace else ''}{issue.workload or issue.name}",
                           f"The auto-healer tried {n} times within {self.cfg.heal_window_seconds // 60} minutes "
                           f"and the problem keeps coming back, so it has stopped acting on this workload.\n"
                           f"Last detail: {issue.detail}", key="escalate:" + issue.key)

    def _perform(self, issue: Issue) -> tuple[str, dict]:
        extra: dict = {}
        if issue.action in (RESTART_POD, DELETE_POD):
            result = self.actions.delete_pod(issue.namespace, issue.name)
            reason = "HealerRestartedPod" if issue.action == RESTART_POD else "HealerDeletedPod"
            self.actions.record_event("Pod", issue.namespace, issue.name, reason, issue.detail, "Warning")
        elif issue.action == FORCE_DELETE:
            result = self.actions.delete_pod(issue.namespace, issue.name, force=True)
        elif issue.action == CORDON_DRAIN:
            result, moved = self.actions.drain_dead_node(issue.name)
            extra["moved_pods"] = moved
            self.actions.record_event("Node", "", issue.name, "HealerDrainedNode",
                                      f"{issue.detail}. Rescheduled {len(moved)} pods.", "Warning")
        elif issue.action == UNCORDON:
            result = self.actions.uncordon(issue.name)
            self.actions.record_event("Node", "", issue.name, "HealerUncordonedNode", issue.detail)
        else:
            result = "skipped"
        return result, extra

    def act(self, issues: list[Issue]) -> None:
        budget = self.cfg.max_actions_per_cycle
        for issue in issues:
            if issue.action == ALERT:
                self._alert_once(issue)
                continue
            # Recovery actions are not limited by escalation
            decision = "act" if issue.action == UNCORDON else self.policy.decide(issue.key)
            if decision in ("cooldown", "escalated"):
                continue
            if decision == "escalate":
                self._escalate(issue)
                continue
            if budget <= 0:
                self._audit(issue, "deferred", "action budget for this cycle used up")
                continue
            budget -= 1
            try:
                result, extra = self._perform(issue)
            except ApiException as e:
                result, extra = f"error: {e.status} {e.reason}", {}
                log.warning("action %s on %s failed: %s", issue.action, issue.name, e)
            self.policy.record(issue.key)
            metrics.ACTIONS.labels(issue.action, issue.kind, issue.namespace or "-",
                                   "dry-run" if self.cfg.dry_run else ("ok" if result in ("ok", "gone") else "error")
                                   ).inc()
            attempt = self.policy.heals_in_window(issue.key)
            self._audit(issue, "heal", result, attempt=f"{attempt}/{self.cfg.max_heals_per_workload}", **extra)
            if self.cfg.notify_actions:
                sev = "critical" if issue.severity == "critical" else "info"
                moved = f"\nPods moved: {len(extra['moved_pods'])}" if extra.get("moved_pods") else ""
                self.notifier.send(sev, f"Auto-healed {issue.kind}: "
                                   f"{issue.namespace + '/' if issue.namespace else ''}{issue.workload or issue.name}",
                                   f"Action: {issue.action} ({result}){' [DRY-RUN]' if self.cfg.dry_run else ''}\n"
                                   f"Detail: {issue.detail}\nAttempt {attempt} of {self.cfg.max_heals_per_workload} "
                                   f"in the current window.{moved}", key=f"heal:{issue.key}:{attempt}")

    # ------------------------------------------------------------------ cycle
    def cycle(self) -> None:
        t0 = time.time()
        with metrics.CYCLE_SECONDS.time():
            nodes, pods, issues, usage = self.observe()
            self.act(issues)
        # refresh gauges + status snapshot
        metrics.ISSUES.clear()
        for (kind, sev, ns), count in Tally((i.kind, i.severity, i.namespace or "-") for i in issues).items():
            metrics.ISSUES.labels(kind, sev, ns).set(count)
        # Escalations end when the problem is no longer seen (fixed by a person, or deleted)
        current = {i.key for i in issues}
        for key in list(self.policy.escalated_keys()):
            if key not in current and self.policy.resolve(key):
                kind, ns, wl = self._escalated.pop(key, ("", "", key))
                self.audit.write(decision="resolved", action="", kind=kind, severity="info", namespace=ns,
                                 target=wl, result="problem gone", detail="escalation closed; auto-healing re-enabled",
                                 dry_run=self.cfg.dry_run)
                self.notifier.send("info", f"Resolved - {kind}: {ns + '/' if ns else ''}{wl}",
                                   "The problem is no longer detected. Auto-healing is active again for this workload.",
                                   key="resolved:" + key)
        metrics.MANUAL.clear()
        for kind, ns, wl in self._escalated.values():
            metrics.MANUAL.labels(kind, ns or "-", wl).set(1)
        node_rows = []
        for n in nodes:
            rc = node_ready_condition(n)
            ready = bool(rc and rc.status == "True")
            metrics.NODE_READY.labels(n.metadata.name).set(1 if ready else 0)
            cpu, mem = usage.get(n.metadata.name, (None, None))
            if cpu is not None:
                metrics.NODE_CPU.labels(n.metadata.name).set(cpu)
                metrics.NODE_MEM.labels(n.metadata.name).set(mem)
            node_rows.append({"name": n.metadata.name, "ready": ready,
                              "unschedulable": bool(n.spec.unschedulable), "cpu_percent": cpu,
                              "memory_percent": mem})
        metrics.PODS_WATCHED.set(len(pods))
        self.last_cycle_ts = time.time()
        metrics.LAST_CYCLE.set(self.last_cycle_ts)
        with self._lock:
            self._status = {"nodes": node_rows, "pods_watched": len(pods),
                            "issues": [vars(i) | {"key": i.key} for i in issues],
                            "cycle_seconds": round(time.time() - t0, 3)}
        self.ready = True
        if issues:
            log.info("cycle done: %d issue(s): %s", len(issues),
                     ", ".join(f"{i.kind}@{i.namespace or i.node}/{i.name}" for i in issues[:8]))


def _load_kube_config() -> None:
    try:
        kconfig.load_incluster_config()
    except kconfig.ConfigException:
        kconfig.load_kube_config()


def run() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = Config.from_env()
    _load_kube_config()
    healer = Healer(cfg, client.CoreV1Api(), client.CustomObjectsApi())
    start_server(healer, cfg.http_port)
    log.info("k8s-health-checker %s started: interval=%ss dry_run=%s scope=%s channels=%s",
             __version__, cfg.check_interval, cfg.dry_run,
             cfg.namespaces or f"all except {cfg.exclude_namespaces}", healer.notifier.channels or "none")
    healer.audit.write(decision="startup", action="", kind="HealerStarted", severity="info", namespace="",
                       target="", result="ok", detail=f"version {__version__}, dry_run={cfg.dry_run}",
                       dry_run=cfg.dry_run)
    healer.notifier.send("info", "Health checker started",
                         f"Version {__version__}. Mode: {'dry-run' if cfg.dry_run else 'active auto-healing'}. "
                         f"Check interval {cfg.check_interval}s.", key="startup")

    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    while not stop.is_set():
        try:
            healer.cycle()
            metrics.CYCLES.labels("ok").inc()
        except Exception:  # noqa: BLE001 - keep running, report via metrics/logs
            metrics.CYCLES.labels("error").inc()
            log.exception("check cycle failed")
        stop.wait(cfg.check_interval)
    log.info("shutting down")
