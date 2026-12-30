"""Builders for fake Kubernetes objects used by the unit tests."""
from datetime import datetime, timedelta, timezone

from kubernetes.client import (V1ContainerState, V1ContainerStateTerminated, V1ContainerStateWaiting,
                               V1ContainerStatus, V1Node, V1NodeCondition, V1NodeSpec, V1NodeStatus,
                               V1ObjectMeta, V1OwnerReference, V1Pod, V1PodSpec,
                               V1PodStatus)

NOW = datetime.now(timezone.utc)


def ago(seconds):
    return NOW - timedelta(seconds=seconds)


def pod(name="api-7d9f-abcde", ns="gratitude", phase="Running", reason=None, message=None,
        owner=("ReplicaSet", "api-7d9f"), hash_="7d9f", containers=None, conditions=None,
        node="hc-worker", deleting=False, annotations=None):
    refs = [V1OwnerReference(api_version="apps/v1", kind=owner[0], name=owner[1], uid="u", controller=True)] \
        if owner else None
    labels = {"pod-template-hash": hash_} if hash_ else {}
    return V1Pod(
        metadata=V1ObjectMeta(name=name, namespace=ns, owner_references=refs, labels=labels,
                              annotations=annotations,
                              deletion_timestamp=ago(10) if deleting else None),
        spec=V1PodSpec(containers=[], node_name=node),
        status=V1PodStatus(phase=phase, reason=reason, message=message,
                           container_statuses=containers, conditions=conditions))


def crashing(restarts=5, last_reason="Error", exit_code=1):
    return V1ContainerStatus(
        name="app", image="x", image_id="", ready=False, restart_count=restarts,
        state=V1ContainerState(waiting=V1ContainerStateWaiting(reason="CrashLoopBackOff")),
        last_state=V1ContainerState(terminated=V1ContainerStateTerminated(reason=last_reason,
                                                                          exit_code=exit_code)))


def waiting(reason, message=""):
    return V1ContainerStatus(name="app", image="x", image_id="", ready=False, restart_count=0,
                             state=V1ContainerState(waiting=V1ContainerStateWaiting(reason=reason,
                                                                                    message=message)))


def node(name="hc-worker", ready="True", since=600, control_plane=False, unschedulable=False,
         cordoned_by_healer=False, pressure=None):
    labels = {"node-role.kubernetes.io/control-plane": ""} if control_plane else {}
    ann = {"healer.k8s-hc.io/cordoned": "true"} if cordoned_by_healer else {}
    conds = [V1NodeCondition(type="Ready", status=ready, last_transition_time=ago(since))]
    if pressure:
        conds.append(V1NodeCondition(type=pressure, status="True", message="low"))
    return V1Node(metadata=V1ObjectMeta(name=name, labels=labels, annotations=ann),
                  spec=V1NodeSpec(unschedulable=unschedulable),
                  status=V1NodeStatus(conditions=conds))
