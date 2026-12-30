"""Changes to the cluster. Every method honours dry-run mode."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from kubernetes import client
from kubernetes.client.rest import ApiException

from .checks import HEALER_ANNOTATION, is_daemonset_or_mirror

log = logging.getLogger("healer.actions")


class K8sActions:
    def __init__(self, core: client.CoreV1Api, dry_run: bool = False):
        self.core = core
        self.dry_run = dry_run

    # ---- pods -------------------------------------------------------------
    def delete_pod(self, namespace: str, name: str, force: bool = False) -> str:
        if self.dry_run:
            return "dry-run"
        body = client.V1DeleteOptions(grace_period_seconds=0) if force else None
        try:
            self.core.delete_namespaced_pod(name, namespace, body=body,
                                            grace_period_seconds=0 if force else None)
            return "ok"
        except ApiException as e:
            if e.status == 404:
                return "gone"
            raise

    # ---- nodes ------------------------------------------------------------
    def cordon(self, node: str) -> str:
        if self.dry_run:
            return "dry-run"
        self.core.patch_node(node, {"spec": {"unschedulable": True},
                                    "metadata": {"annotations": {HEALER_ANNOTATION: "true"}}})
        return "ok"

    def uncordon(self, node: str) -> str:
        if self.dry_run:
            return "dry-run"
        self.core.patch_node(node, {"spec": {"unschedulable": False},
                                    "metadata": {"annotations": {HEALER_ANNOTATION: None}}})
        return "ok"

    def drain_dead_node(self, node: str) -> tuple[str, list[str]]:
        """Cordon a NotReady node and force-delete its pods so controllers recreate them elsewhere.

        The kubelet on a dead node cannot confirm a graceful shutdown, so a normal eviction would
        leave pods stuck in Terminating for minutes. DaemonSet and static (mirror) pods are skipped.
        """
        result = self.cordon(node)
        moved: list[str] = []
        pods = self.core.list_pod_for_all_namespaces(field_selector=f"spec.nodeName={node}").items
        for p in pods:
            if is_daemonset_or_mirror(p):
                continue
            moved.append(f"{p.metadata.namespace}/{p.metadata.name}")
            if not self.dry_run:
                self.delete_pod(p.metadata.namespace, p.metadata.name, force=True)
        return result, moved

    # ---- events (visible in `kubectl describe` and `kubectl get events`) ---
    def record_event(self, kind: str, namespace: str, name: str, reason: str, message: str,
                     event_type: str = "Normal") -> None:
        if self.dry_run:
            return
        now = datetime.now(timezone.utc)
        ns = namespace or "default"
        ev = client.CoreV1Event(
            metadata=client.V1ObjectMeta(generate_name=f"{name}.healer-"),
            involved_object=client.V1ObjectReference(kind=kind, name=name,
                                                     namespace=namespace or None),
            reason=reason, message=message[:1000], type=event_type,
            source=client.V1EventSource(component="k8s-health-checker"),
            first_timestamp=now, last_timestamp=now, count=1)
        try:
            self.core.create_namespaced_event(ns, ev)
        except ApiException as e:
            log.debug("could not record event: %s", e)
