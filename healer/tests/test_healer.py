"""Healer loop with a fake Kubernetes API: verifies decisions, dry-run, budget and escalation."""
from unittest.mock import MagicMock

from healer.checks import Issue, RESTART_POD
from healer.config import Config
from healer.main import Healer


def make(tmp_path, **kw):
    cfg = Config(audit_log_path=str(tmp_path / "audit.jsonl"), **kw)
    core = MagicMock()
    h = Healer(cfg, core, custom=None)
    return h, core


def crash_issue(n=1):
    return Issue("CrashLoopBackOff", "warning", RESTART_POD, "boom", namespace="gratitude",
                 name=f"api-{n}", workload="Deployment/api")


def test_restart_deletes_pod_and_audits(tmp_path):
    h, core = make(tmp_path)
    h.act([crash_issue()])
    core.delete_namespaced_pod.assert_called_once()
    [entry] = [a for a in h.audit.recent() if a["decision"] == "heal"]
    assert entry["result"] == "ok" and entry["target"] == "Deployment/api"
    assert (tmp_path / "audit.jsonl").read_text().count("\n") == 1


def test_dry_run_changes_nothing(tmp_path):
    h, core = make(tmp_path, dry_run=True)
    h.act([crash_issue()])
    core.delete_namespaced_pod.assert_not_called()
    assert h.audit.recent()[0]["result"] == "dry-run"


def test_cooldown_blocks_second_action(tmp_path):
    h, core = make(tmp_path, action_cooldown_seconds=600)
    h.act([crash_issue(1)])
    h.act([crash_issue(2)])  # same workload, new pod name
    assert core.delete_namespaced_pod.call_count == 1


def test_escalates_after_max_heals(tmp_path):
    h, core = make(tmp_path, action_cooldown_seconds=0, max_heals_per_workload=2)
    for n in range(4):
        h.act([crash_issue(n)])
    assert core.delete_namespaced_pod.call_count == 2
    decisions = [a["decision"] for a in h.audit.recent()]
    assert "escalate" in decisions
    assert h._escalated


def test_escalation_resolves_when_problem_disappears(tmp_path):
    from types import SimpleNamespace

    from .helpers import crashing, node, pod

    h, core = make(tmp_path, action_cooldown_seconds=0, max_heals_per_workload=1)
    core.list_node.return_value = SimpleNamespace(items=[node()])
    broken = SimpleNamespace(items=[pod(containers=[crashing()])])
    fixed = SimpleNamespace(items=[pod()])
    core.list_pod_for_all_namespaces.side_effect = [broken, broken, broken, fixed]
    h.cycle()          # heal 1/1
    h.cycle()          # escalate
    h.cycle()          # still escalated: no action
    assert core.delete_namespaced_pod.call_count == 1
    assert h.status()["escalated"]
    h.cycle()          # pod healthy again -> resolved
    assert not h.status()["escalated"]
    assert h.audit.recent()[0]["decision"] == "resolved"


def test_action_budget_per_cycle(tmp_path):
    h, core = make(tmp_path, max_actions_per_cycle=2)
    issues = [Issue("Evicted", "info", "delete_pod", "x", namespace="g", name=f"p{n}", workload=f"Pod/p{n}")
              for n in range(5)]
    h.act(issues)
    assert core.delete_namespaced_pod.call_count == 2
    assert sum(1 for a in h.audit.recent() if a["decision"] == "deferred") == 3


def test_full_cycle_and_status_page(tmp_path):
    from types import SimpleNamespace

    from healer.server import render_index

    from .helpers import crashing, node, pod

    h, core = make(tmp_path)
    core.list_node.return_value = SimpleNamespace(items=[node("hc-worker"), node("hc-worker2", ready="Unknown",
                                                                                   since=300)])
    core.list_pod_for_all_namespaces.side_effect = [
        SimpleNamespace(items=[pod(containers=[crashing()]), pod(name="x", ns="kube-system")]),  # observe
        SimpleNamespace(items=[pod(name="on-dead-node", node="hc-worker2")]),                   # drain
    ]
    h.cycle()
    kinds = {i["kind"] for i in h.status()["issues"]}
    assert kinds == {"NodeNotReady", "CrashLoopBackOff"}
    core.patch_node.assert_called_once()                       # cordon
    assert core.delete_namespaced_pod.call_count == 2          # crashloop restart + forced move
    assert h.status()["pods_watched"] == 1                     # kube-system excluded
    page = render_index(h)
    assert "NotReady" in page and "CrashLoopBackOff" in page and "cordon_drain" in page
    assert h.healthy()
