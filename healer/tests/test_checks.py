from healer.checks import (ALERT, CORDON_DRAIN, DELETE_POD, RESTART_POD, UNCORDON, classify_node,
                           classify_pod, parse_cpu, parse_memory, workload_of)
from healer.config import Config
from kubernetes.client import V1PodCondition

from .helpers import NOW, ago, crashing, node, pod, waiting

CFG = Config()


def test_workload_of_deployment_pod():
    assert workload_of(pod()) == "Deployment/api"


def test_workload_of_bare_pod_and_statefulset():
    assert workload_of(pod(owner=None, hash_=None)) == "Pod/api-7d9f-abcde"
    assert workload_of(pod(owner=("StatefulSet", "pg"), hash_=None)) == "StatefulSet/pg"


def test_healthy_pod_has_no_issues():
    assert classify_pod(pod(), CFG, NOW) == []


def test_crashloop_above_threshold_is_restarted():
    [i] = classify_pod(pod(containers=[crashing(restarts=4)]), CFG, NOW)
    assert (i.kind, i.action, i.severity) == ("CrashLoopBackOff", RESTART_POD, "warning")
    assert i.workload == "Deployment/api"


def test_crashloop_below_threshold_is_left_alone():
    assert classify_pod(pod(containers=[crashing(restarts=1)]), CFG, NOW) == []


def test_oomkilled_gets_memory_hint():
    [i] = classify_pod(pod(containers=[crashing(last_reason="OOMKilled", exit_code=137)]), CFG, NOW)
    assert "OOMKilled" in i.detail and "memory limit" in i.detail


def test_evicted_pod_is_cleaned_up():
    [i] = classify_pod(pod(phase="Failed", reason="Evicted", message="ephemeral storage"), CFG, NOW)
    assert (i.kind, i.action, i.severity) == ("Evicted", DELETE_POD, "info")


def test_eviction_recorded_only_in_disruption_condition():
    cond = V1PodCondition(type="DisruptionTarget", status="True", reason="TerminationByKubelet",
                          message="ephemeral local storage usage exceeds the limit")
    [i] = classify_pod(pod(phase="Failed", owner=None, hash_=None, conditions=[cond]), CFG, NOW)
    assert (i.kind, i.action) == ("Evicted", DELETE_POD)
    assert "ephemeral" in i.detail


def test_failed_pod_detail_shows_exit_code():
    from kubernetes.client import V1ContainerState, V1ContainerStateTerminated, V1ContainerStatus
    cs = V1ContainerStatus(name="app", image="x", image_id="", ready=False, restart_count=0,
                           state=V1ContainerState(terminated=V1ContainerStateTerminated(reason="Error", exit_code=2)))
    [i] = classify_pod(pod(phase="Failed", owner=None, hash_=None, containers=[cs]), CFG, NOW)
    assert i.kind == "FailedPod" and "code 2" in i.detail and "unknown" not in i.detail


def test_failed_job_pod_is_kept_for_the_job_controller():
    assert classify_pod(pod(phase="Failed", owner=("Job", "migrate"), hash_=None), CFG, NOW) == []


def test_failed_bare_pod_is_cleaned_up():
    [i] = classify_pod(pod(phase="Failed", reason="Error", owner=None, hash_=None), CFG, NOW)
    assert i.action == DELETE_POD


def test_image_pull_error_only_alerts():
    [i] = classify_pod(pod(phase="Pending", containers=[waiting("ImagePullBackOff", "not found")]), CFG, NOW)
    assert (i.kind, i.action) == ("ImagePullBackOff", ALERT)


def test_unschedulable_alerts_after_grace():
    cond = V1PodCondition(type="PodScheduled", status="False", reason="Unschedulable",
                          message="0/3 nodes available", last_transition_time=ago(400))
    [i] = classify_pod(pod(phase="Pending", conditions=[cond]), CFG, NOW)
    assert (i.kind, i.action) == ("Unschedulable", ALERT)
    cond.last_transition_time = ago(30)
    assert classify_pod(pod(phase="Pending", conditions=[cond]), CFG, NOW) == []


def test_not_ready_running_pod_alerts():
    cond = V1PodCondition(type="Ready", status="False", last_transition_time=ago(600))
    [i] = classify_pod(pod(conditions=[cond]), CFG, NOW)
    assert (i.kind, i.action) == ("PodNotReady", ALERT)


def test_terminating_pod_is_ignored():
    assert classify_pod(pod(containers=[crashing()], deleting=True), CFG, NOW) == []


def test_ready_node_is_fine():
    assert classify_node(node(), CFG, NOW) == []


def test_notready_worker_is_drained_after_grace():
    [i] = classify_node(node(ready="Unknown", since=120), CFG, NOW)
    assert (i.kind, i.action, i.severity) == ("NodeNotReady", CORDON_DRAIN, "critical")


def test_drained_node_is_not_drained_again():
    n = node(ready="Unknown", since=300, unschedulable=True, cordoned_by_healer=True)
    [i] = classify_node(n, CFG, NOW, movable_pods=0)
    assert (i.kind, i.action, i.severity) == ("NodeStillDown", ALERT, "critical")


def test_cordoned_node_with_pods_left_is_drained_again():
    n = node(ready="Unknown", since=300, unschedulable=True, cordoned_by_healer=True)
    [i] = classify_node(n, CFG, NOW, movable_pods=2)
    assert i.action == CORDON_DRAIN


def test_notready_within_grace_waits():
    assert classify_node(node(ready="Unknown", since=20), CFG, NOW) == []


def test_notready_control_plane_only_alerts():
    [i] = classify_node(node(name="hc-control-plane", ready="False", since=300, control_plane=True), CFG, NOW)
    assert i.action == ALERT


def test_node_healing_can_be_disabled():
    cfg = Config(node_healing_enabled=False)
    [i] = classify_node(node(ready="Unknown", since=300), cfg, NOW)
    assert i.action == ALERT


def test_recovered_node_cordoned_by_healer_is_uncordoned():
    [i] = classify_node(node(unschedulable=True, cordoned_by_healer=True), CFG, NOW)
    assert i.action == UNCORDON


def test_node_cordoned_by_a_human_is_not_touched():
    assert classify_node(node(unschedulable=True), CFG, NOW) == []


def test_pressure_conditions_alert():
    [i] = classify_node(node(pressure="MemoryPressure"), CFG, NOW)
    assert (i.kind, i.action) == ("MemoryPressure", ALERT)


def test_watch_scope():
    cfg = Config()
    assert cfg.watches("gratitude") and not cfg.watches("kube-system")
    assert Config(namespaces=["a"]).watches("a") and not Config(namespaces=["a"]).watches("gratitude")


def test_quantity_parsing():
    assert parse_cpu("250m") == 0.25 and parse_cpu("2") == 2 and abs(parse_cpu("500000000n") - 0.5) < 1e-9
    assert parse_memory("1Gi") == 2**30 and parse_memory("512Mi") == 512 * 2**20 and parse_memory("1000") == 1000
