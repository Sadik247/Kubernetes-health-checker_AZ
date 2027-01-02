"""Health checks: pure functions that turn Kubernetes objects into Issues.

No API calls happen here, which keeps the decision logic easy to unit-test.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from .config import Config

# Actions the healer can take
RESTART_POD = "restart_pod"      # delete the pod; its controller creates a fresh one
DELETE_POD = "delete_pod"        # clean up a dead (Failed / Evicted) pod
FORCE_DELETE = "force_delete"    # pod stuck on a dead node: delete with grace 0 so it reschedules
CORDON_DRAIN = "cordon_drain"    # node NotReady: stop scheduling + move its pods away
UNCORDON = "uncordon"            # node recovered: allow scheduling again
ALERT = "alert"                  # needs a human: notify only

SEVERITIES = ("info", "warning", "critical")

# Waiting reasons the healer cannot fix by restarting
NEEDS_HUMAN_REASONS = {
    "ImagePullBackOff", "ErrImagePull", "InvalidImageName",
    "CreateContainerConfigError", "CreateContainerError",
}

HEALER_ANNOTATION = "healer.k8s-hc.io/cordoned"


@dataclass
class Issue:
    kind: str            # e.g. CrashLoopBackOff, Evicted, NodeNotReady
    severity: str        # info | warning | critical
    action: str          # one of the action constants above
    detail: str
    namespace: str = ""
    name: str = ""       # pod or node name
    workload: str = ""   # Deployment/foo, StatefulSet/bar, Node/x ...
    node: str = ""

    @property
    def key(self) -> str:
        """Stable identity used for cooldowns, escalation and notification de-duplication."""
        target = self.workload or f"{self.namespace}/{self.name}"
        return f"{self.kind}:{self.namespace}:{target}"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _age_seconds(ts, now: datetime) -> float:
    if ts is None:
        return 0.0
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return (now - ts).total_seconds()


def workload_of(pod) -> str:
    """Return 'Kind/name' of the controller that owns this pod."""
    refs = pod.metadata.owner_references or []
    ctrl = next((r for r in refs if getattr(r, "controller", False)), refs[0] if refs else None)
    if ctrl is None:
        return f"Pod/{pod.metadata.name}"
    if ctrl.kind == "ReplicaSet":
        labels = pod.metadata.labels or {}
        h = labels.get("pod-template-hash")
        if h and ctrl.name.endswith("-" + h):
            return f"Deployment/{ctrl.name[: -len(h) - 1]}"
    return f"{ctrl.kind}/{ctrl.name}"


def _owner_kind(pod) -> str:
    return workload_of(pod).split("/", 1)[0]


def is_daemonset_or_mirror(pod) -> bool:
    ann = pod.metadata.annotations or {}
    return _owner_kind(pod) == "DaemonSet" or "kubernetes.io/config.mirror" in ann


EVICTION_DISRUPTION_REASONS = {"TerminationByKubelet", "EvictionByEvictionAPI", "PreemptionByScheduler",
                               "DeletionByTaintManager"}


def _disruption_condition(pod):
    for c in (pod.status.conditions or []):
        if c.type == "DisruptionTarget" and c.status == "True":
            return c
    return None


def is_evicted(pod) -> bool:
    """Evicted by the kubelet or the API. Newer Kubernetes may leave status.reason empty and
    record the eviction in the DisruptionTarget condition instead."""
    st = pod.status
    if (st.reason or "") == "Evicted":
        return True
    c = _disruption_condition(pod)
    if c is not None and c.reason in EVICTION_DISRUPTION_REASONS:
        return True
    return "evict" in (st.message or "").lower()


def eviction_message(pod) -> str:
    c = _disruption_condition(pod)
    msg = pod.status.message or (c.message if c else "") or "node pressure"
    return msg[:300]


def failure_summary(pod) -> str:
    """Short human-readable reason for a Failed pod (container exit reasons/codes)."""
    st = pod.status
    parts = [st.reason] if st.reason else []
    for cs in (st.container_statuses or []):
        t = cs.state.terminated if cs.state else None
        if t:
            parts.append(f"container '{cs.name}' {t.reason or 'exited'} (code {t.exit_code})")
    if st.message:
        parts.append(st.message[:200])
    return "; ".join(parts) or "no reason reported"


def classify_pod(pod, cfg: Config, now: datetime | None = None) -> list[Issue]:
    """Inspect one pod and return the problems found (usually zero or one)."""
    now = now or _now()
    md, st = pod.metadata, pod.status
    base = dict(namespace=md.namespace, name=md.name, workload=workload_of(pod),
                node=(pod.spec.node_name or "") if pod.spec else "")
    issues: list[Issue] = []

    if md.deletion_timestamp is not None:
        return issues  # already going away; node logic handles pods stuck on dead nodes

    phase = st.phase if st else None

    # 1. Evicted / Failed pods: dead objects that only clutter the cluster
    if phase == "Failed":
        if is_evicted(pod):
            issues.append(Issue("Evicted", "info", DELETE_POD,
                                f"Pod was evicted: {eviction_message(pod)}", **base))
        elif _owner_kind(pod) not in ("Job", "CronJob"):
            issues.append(Issue("FailedPod", "info", DELETE_POD,
                                f"Pod is in phase Failed: {failure_summary(pod)}", **base))
        return issues
    if phase == "Succeeded":
        return issues

    # 2. Containers in trouble
    for cs in (st.container_statuses or []):
        waiting = cs.state.waiting if cs.state else None
        reason = waiting.reason if waiting else None
        if reason == "CrashLoopBackOff" and cs.restart_count >= cfg.crashloop_restart_threshold:
            last = cs.last_state.terminated if cs.last_state else None
            why = f"; last exit: {last.reason} (code {last.exit_code})" if last else ""
            hint = " - memory limit too low?" if last and last.reason == "OOMKilled" else ""
            issues.append(Issue("CrashLoopBackOff", "warning", RESTART_POD,
                                f"Container '{cs.name}' restarted {cs.restart_count} times{why}{hint}", **base))
            break
        if reason in NEEDS_HUMAN_REASONS:
            issues.append(Issue(reason, "warning", ALERT,
                                f"Container '{cs.name}': {reason} - {waiting.message or ''}".strip(" -"), **base))
            break

    # 3. Pending because it cannot be scheduled
    if phase == "Pending":
        for c in (st.conditions or []):
            if c.type == "PodScheduled" and c.status == "False" and c.reason == "Unschedulable":
                if _age_seconds(c.last_transition_time, now) >= cfg.pending_alert_seconds:
                    issues.append(Issue("Unschedulable", "warning", ALERT,
                                        f"Pending for {int(_age_seconds(c.last_transition_time, now))}s: {c.message}",
                                        **base))

    # 4. Running but never becomes Ready (readiness probe failing)
    if phase == "Running" and not issues:
        for c in (st.conditions or []):
            if c.type == "Ready" and c.status == "False":
                age = _age_seconds(c.last_transition_time, now)
                if age >= cfg.not_ready_alert_seconds:
                    issues.append(Issue("PodNotReady", "warning", ALERT,
                                        f"Running but not Ready for {int(age)}s", **base))
    return issues


def node_ready_condition(node):
    for c in (node.status.conditions or []):
        if c.type == "Ready":
            return c
    return None


def is_control_plane(node) -> bool:
    labels = node.metadata.labels or {}
    return "node-role.kubernetes.io/control-plane" in labels


def classify_node(node, cfg: Config, now: datetime | None = None, movable_pods: int | None = None) -> list[Issue]:
    """movable_pods: pods on this node that a drain would move (None = unknown, drain anyway)."""
    now = now or _now()
    name = node.metadata.name
    base = dict(name=name, workload=f"Node/{name}", node=name)
    issues: list[Issue] = []
    ready = node_ready_condition(node)
    ann = node.metadata.annotations or {}
    cordoned_by_us = ann.get(HEALER_ANNOTATION) == "true"
    unschedulable = bool(node.spec.unschedulable) if node.spec else False

    if ready is None or ready.status != "True":
        age = _age_seconds(ready.last_transition_time if ready else None, now)
        if age >= cfg.node_notready_grace_seconds:
            if is_control_plane(node):
                issues.append(Issue("NodeNotReady", "critical", ALERT,
                                    f"Control-plane node NotReady for {int(age)}s (not drained automatically)",
                                    **base))
            elif cfg.node_healing_enabled:
                already_drained = cordoned_by_us and unschedulable and movable_pods == 0
                if already_drained:
                    # Nothing left to move: keep reporting, but do not repeat empty drains
                    issues.append(Issue("NodeStillDown", "critical", ALERT,
                                        f"Node NotReady for {int(age)}s. Already cordoned and its workloads moved; "
                                        f"the machine itself needs checking", **base))
                else:
                    issues.append(Issue("NodeNotReady", "critical", CORDON_DRAIN,
                                        f"Node NotReady for {int(age)}s: cordon and move workloads to healthy nodes",
                                        **base))
            else:
                issues.append(Issue("NodeNotReady", "critical", ALERT,
                                    f"Node NotReady for {int(age)}s (node healing disabled)", **base))
        return issues

    # Ready again after we cordoned it -> give it back to the scheduler
    if cordoned_by_us and unschedulable:
        issues.append(Issue("NodeRecovered", "info", UNCORDON, "Node is Ready again: uncordon", **base))

    for c in (node.status.conditions or []):
        if c.type in ("MemoryPressure", "DiskPressure", "PIDPressure") and c.status == "True":
            issues.append(Issue(c.type, "warning", ALERT, f"{c.type}: {c.message or ''}".strip(": "), **base))
    return issues


def parse_cpu(q: str) -> float:
    """Kubernetes CPU quantity -> cores."""
    q = str(q)
    if q.endswith("n"):
        return float(q[:-1]) / 1e9
    if q.endswith("u"):
        return float(q[:-1]) / 1e6
    if q.endswith("m"):
        return float(q[:-1]) / 1e3
    return float(q)


_MEM = {"Ki": 2**10, "Mi": 2**20, "Gi": 2**30, "Ti": 2**40, "K": 1e3, "M": 1e6, "G": 1e9, "T": 1e12}


def parse_memory(q: str) -> float:
    """Kubernetes memory quantity -> bytes."""
    q = str(q)
    for suf in ("Ki", "Mi", "Gi", "Ti", "K", "M", "G", "T"):
        if q.endswith(suf):
            return float(q[: -len(suf)]) * _MEM[suf]
    return float(q)
