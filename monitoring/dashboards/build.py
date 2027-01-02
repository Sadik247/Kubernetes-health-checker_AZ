#!/usr/bin/env python3
"""Generates the Grafana dashboards (JSON) for the project. Run: python3 build.py

Dashboards are loaded by Grafana's sidecar from ConfigMaps labelled grafana_dashboard=1
(see kustomization.yaml). Data sources: Prometheus (uid 'prometheus', created by the chart)
and 'Healer API' (Infinity plugin, uid 'healer-api') for the audit log table.
"""
import json
from pathlib import Path

PROM = {"type": "prometheus", "uid": "prometheus"}
API = {"type": "yesoreyeram-infinity-datasource", "uid": "healer-api"}
HEALER_URL = "http://k8s-health-checker.healer.svc:8080"
_id = 0


def nid():
    global _id
    _id += 1
    return _id


def tgt(expr, legend="", instant=False, fmt=None):
    t = {"datasource": PROM, "expr": expr, "legendFormat": legend, "refId": chr(64 + nid() % 26 or 1)}
    if instant:
        t.update(instant=True, range=False)
    if fmt:
        t["format"] = fmt
    return t


def pos(x, y, w, h):
    return {"x": x, "y": y, "w": w, "h": h}


def thresholds(*steps):
    return {"mode": "absolute", "steps": [{"color": c, "value": v} for v, c in steps]}


def stat(title, expr, x, y, w=4, h=4, unit="short", steps=((None, "green"),), desc="", mappings=None,
         decimals=None):
    d = {"type": "stat", "title": title, "description": desc, "id": nid(), "gridPos": pos(x, y, w, h),
         "datasource": PROM, "targets": [tgt(expr, instant=True)],
         "options": {"reduceOptions": {"calcs": ["lastNotNull"]}, "colorMode": "background",
                     "graphMode": "none", "textMode": "value"},
         "fieldConfig": {"defaults": {"unit": unit, "thresholds": thresholds(*steps),
                                      "mappings": mappings or []}, "overrides": []}}
    if decimals is not None:
        d["fieldConfig"]["defaults"]["decimals"] = decimals
    return d


def ts(title, targets, x, y, w=12, h=8, unit="short", stack=False, bars=False, desc="", max_=None):
    custom = {"drawStyle": "bars" if bars else "line", "fillOpacity": 60 if bars else 15, "lineWidth": 2,
              "showPoints": "never", "stacking": {"mode": "normal" if stack else "none"}}
    d = {"type": "timeseries", "title": title, "description": desc, "id": nid(), "gridPos": pos(x, y, w, h),
         "datasource": PROM, "targets": targets,
         "options": {"legend": {"displayMode": "table", "placement": "right", "calcs": ["lastNotNull", "max"]},
                     "tooltip": {"mode": "multi", "sort": "desc"}},
         "fieldConfig": {"defaults": {"unit": unit, "custom": custom}, "overrides": []}}
    if max_ is not None:
        d["fieldConfig"]["defaults"]["max"] = max_
        d["fieldConfig"]["defaults"]["min"] = 0
    return d


def timeline(title, expr, legend, x, y, w=24, h=7, mappings=None, desc="", steps=((None, "green"),)):
    return {"type": "state-timeline", "title": title, "description": desc, "id": nid(), "gridPos": pos(x, y, w, h),
            "datasource": PROM, "targets": [tgt(expr, legend)],
            "options": {"showValue": "never", "mergeValues": True, "rowHeight": 0.8,
                        "legend": {"showLegend": False}},
            "fieldConfig": {"defaults": {"mappings": mappings or [], "thresholds": thresholds(*steps),
                                         "color": {"mode": "thresholds"}}, "overrides": []}}


def table(title, expr, x, y, w=12, h=8, desc="", hide=(), rename=None):
    excl = {k: True for k in ("Time", "__name__", "job", "instance", "endpoint", "service", "pod", "container",
                              "prometheus", *hide)}
    return {"type": "table", "title": title, "description": desc, "id": nid(), "gridPos": pos(x, y, w, h),
            "datasource": PROM, "targets": [tgt(expr, instant=True, fmt="table")],
            "transformations": [{"id": "organize", "options": {"excludeByName": excl,
                                                                "renameByName": rename or {}}}],
            "options": {"showHeader": True, "cellHeight": "sm"},
            "fieldConfig": {"defaults": {}, "overrides": []}}


def row(title, y):
    return {"type": "row", "title": title, "id": nid(), "gridPos": pos(0, y, 24, 1), "collapsed": False, "panels": []}


def dashboard(uid, title, desc, panels, refresh="30s", time_from="now-3h"):
    return {"uid": uid, "title": title, "description": desc, "tags": ["k8s-health-checker"], "timezone": "browser",
            "schemaVersion": 39, "version": 1, "editable": True, "refresh": refresh,
            "time": {"from": time_from, "to": "now"}, "panels": panels,
            "links": [{"title": "Cluster health", "type": "link", "url": "/d/k8s-hc-cluster-health"},
                      {"title": "Auto-healing", "type": "link", "url": "/d/k8s-hc-auto-healing"},
                      {"title": "Healer status page", "type": "link", "url": "http://localhost:30800",
                       "targetBlank": True}],
            "annotations": {"list": []}, "templating": {"list": []}}


READY_MAP = [{"type": "value", "options": {"1": {"text": "Ready", "color": "green"},
                                           "0": {"text": "NotReady", "color": "red"}}}]
WATCHED = 'namespace!~"kube-system|kube-public|kube-node-lease|local-path-storage|ingress-nginx|monitoring|healer"'

# --------------------------------------------------------------------------- cluster health
cluster = dashboard(
    "k8s-hc-cluster-health", "K8s Health Checker / Cluster Health",
    "Real-time and historical health of nodes, pods and alerts in the kind cluster.",
    [
        row("Right now", 0),
        stat("Nodes Ready", 'sum(healer_node_ready) or vector(0)', 0, 1,
             desc="Nodes reporting Ready, as seen by the healer",
             steps=((None, "red"), (2, "orange"), (3, "green"))),
        stat("Pods watched", 'max(healer_pods_watched) or vector(0)', 4, 1, steps=((None, "blue"),)),
        stat("Open issues", 'sum(healer_issues) or vector(0)', 8, 1,
             steps=((None, "green"), (1, "orange"))),
        stat("Critical issues", 'sum(healer_issues{severity="critical"}) or vector(0)', 12, 1,
             steps=((None, "green"), (1, "red"))),
        stat("Needs a person", 'sum(healer_manual_intervention_required) or vector(0)', 16, 1,
             desc="Workloads the healer escalated and stopped touching", steps=((None, "green"), (1, "red"))),
        stat("Firing alerts", 'count(ALERTS{alertstate="firing", project="k8s-health-checker"}) or vector(0)',
             20, 1, steps=((None, "green"), (1, "orange"))),

        row("Nodes", 5),
        timeline("Node readiness", 'healer_node_ready', "{{node}}", 0, 6, h=6, mappings=READY_MAP,
                 desc="Green = Ready, red = NotReady. Shows node failures and recoveries over time.",
                 steps=((None, "red"), (1, "green"))),
        ts("Node CPU (% of allocatable)", [tgt('healer_node_cpu_percent', "{{node}}")], 0, 12, unit="percent"),
        ts("Node memory (% of allocatable)", [tgt('healer_node_memory_percent', "{{node}}")], 12, 12,
           unit="percent"),

        row("Workloads", 20),
        ts("Pods by phase (watched namespaces)",
           [tgt(f'sum by (phase) (kube_pod_status_phase{{{WATCHED}}})', "{{phase}}")], 0, 21, stack=True),
        ts("Container restarts (per 5 min)",
           [tgt(f'sum by (namespace, pod) (increase(kube_pod_container_status_restarts_total{{{WATCHED}}}[5m])) > 0',
                "{{namespace}}/{{pod}}")], 12, 21, bars=True),
        table("Deployments: available vs desired",
              f'kube_deployment_status_replicas_available{{{WATCHED}}}', 0, 29, w=12, h=9,
              rename={"Value": "available replicas", "deployment": "deployment", "namespace": "namespace"},
              hide=("uid",)),
        ts("HPA replicas (current vs max)",
           [tgt('kube_horizontalpodautoscaler_status_current_replicas', "{{horizontalpodautoscaler}} current"),
            tgt('kube_horizontalpodautoscaler_spec_max_replicas', "{{horizontalpodautoscaler}} max")],
           12, 29, h=9),

        row("Alerts", 38),
        timeline("Alert history (project rules)",
                 'max by (alertname, namespace, severity) (ALERTS{alertstate="firing", project="k8s-health-checker"})',
                 "{{severity}} · {{alertname}} {{namespace}}", 0, 39, h=9,
                 mappings=[{"type": "value", "options": {"1": {"text": "firing", "color": "red"}}}],
                 desc="Each bar is a period during which the alert was firing.", steps=((None, "red"),)),
        table("Firing now", 'ALERTS{alertstate="firing", project="k8s-health-checker"}', 0, 48, w=24, h=7,
              hide=("Value", "alertstate", "project")),
    ])

# --------------------------------------------------------------------------- auto-healing
healing = dashboard(
    "k8s-hc-auto-healing", "K8s Health Checker / Auto-Healing",
    "What the auto-healer did, when, and whether it worked. Includes the audit log.",
    [
        row("Selected time range", 0),
        stat("Healing actions", 'sum(increase(healer_actions_total{result!="dry-run"}[$__range])) or vector(0)',
             0, 1, steps=((None, "blue"),), decimals=0),
        stat("Escalations", 'sum(increase(healer_escalations_total[$__range])) or vector(0)', 4, 1,
             steps=((None, "green"), (1, "red")), decimals=0),
        stat("Notifications sent", 'sum(increase(healer_notifications_total{result="ok"}[$__range])) or vector(0)',
             8, 1, steps=((None, "blue"),), decimals=0),
        stat("Notification errors", 'sum(increase(healer_notifications_total{result="error"}[$__range])) or vector(0)',
             12, 1, steps=((None, "green"), (1, "red")), decimals=0),
        stat("Last check", 'time() - max(healer_last_cycle_timestamp_seconds)', 16, 1, unit="s",
             steps=((None, "green"), (90, "orange"), (180, "red")), desc="Seconds since the last completed check"),
        stat("Mode", 'max(healer_dry_run)', 20, 1,
             mappings=[{"type": "value", "options": {"0": {"text": "Auto-healing ON", "color": "green"},
                                                     "1": {"text": "Dry-run", "color": "orange"}}}]),

        row("Actions over time", 5),
        ts("Healing actions by type",
           [tgt('sum by (action, kind) (increase(healer_actions_total[$__rate_interval])) > 0',
                "{{action}} · {{kind}}")], 0, 6, w=16, bars=True, stack=True),
        ts("Actions by namespace",
           [tgt('sum by (namespace) (increase(healer_actions_total[$__rate_interval])) > 0', "{{namespace}}")],
           16, 6, w=8, bars=True, stack=True),
        ts("Escalations and notifications",
           [tgt('sum by (kind) (increase(healer_escalations_total[$__rate_interval])) > 0', "escalated · {{kind}}"),
            tgt('sum by (channel, result) (increase(healer_notifications_total[$__rate_interval])) > 0',
                "notify {{channel}} {{result}}")], 0, 14, bars=True),
        ts("Check loop health",
           [tgt('histogram_quantile(0.95, sum by (le) (rate(healer_check_duration_seconds_bucket[5m])))',
                "p95 cycle duration (s)"),
            tgt('sum by (result) (rate(healer_check_cycles_total[5m])) * 60', "cycles/min {{result}}")], 12, 14),

        row("Audit", 22),
        table("Actions taken (totals since healer start)",
              'sum by (action, kind, namespace, result) (healer_actions_total) > 0', 0, 23, w=10, h=10,
              rename={"Value": "count"}),
        {"type": "table", "title": "Audit log (latest 200 decisions)", "id": nid(), "gridPos": pos(10, 23, 14, 10),
         "description": "Read live from the healer API (/api/actions) through the Infinity data source.",
         "datasource": API,
         "targets": [{"refId": "A", "datasource": API, "type": "json", "source": "url", "parser": "backend",
                      "format": "table", "url": f"{HEALER_URL}/api/actions?limit=200",
                      "url_options": {"method": "GET", "data": ""}, "root_selector": "",
                      "columns": [{"selector": s, "text": t, "type": ty} for s, t, ty in (
                          ("time", "Time", "timestamp"), ("decision", "Decision", "string"),
                          ("action", "Action", "string"), ("kind", "Problem", "string"),
                          ("severity", "Severity", "string"), ("namespace", "Namespace", "string"),
                          ("target", "Target", "string"), ("result", "Result", "string"),
                          ("attempt", "Attempt", "string"), ("detail", "Detail", "string"))]}],
         "options": {"showHeader": True, "cellHeight": "sm", "sortBy": [{"displayName": "Time", "desc": True}]},
         "fieldConfig": {"defaults": {}, "overrides": [
             {"matcher": {"id": "byName", "options": "Decision"},
              "properties": [{"id": "custom.cellOptions", "value": {"type": "color-text"}},
                             {"id": "mappings", "value": [{"type": "value", "options": {
                                 "heal": {"color": "blue"}, "escalate": {"color": "red"},
                                 "resolved": {"color": "green"}, "alert": {"color": "orange"}}}]}]},
             {"matcher": {"id": "byName", "options": "Detail"},
              "properties": [{"id": "custom.width", "value": 420}]}]}},
    ], time_from="now-6h")

out = Path(__file__).parent
for name, d in (("cluster-health.json", cluster), ("auto-healing.json", healing)):
    (out / name).write_text(json.dumps(d, indent=2) + "\n")
    print("wrote", name, len(d["panels"]), "panels")
