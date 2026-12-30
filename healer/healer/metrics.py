"""Prometheus metrics exposed on /metrics (scraped through a ServiceMonitor)."""
from prometheus_client import Counter, Gauge, Histogram

ACTIONS = Counter("healer_actions_total", "Healing actions taken",
                  ["action", "kind", "namespace", "result"])
ISSUES = Gauge("healer_issues", "Problems found in the last check cycle",
               ["kind", "severity", "namespace"])
ESCALATIONS = Counter("healer_escalations_total", "Workloads handed over to a human",
                      ["kind", "namespace"])
MANUAL = Gauge("healer_manual_intervention_required",
               "1 while a workload is escalated and the healer has stopped touching it",
               ["kind", "namespace", "workload"])
NODE_READY = Gauge("healer_node_ready", "1 if the node is Ready", ["node"])
NODE_CPU = Gauge("healer_node_cpu_percent", "Node CPU usage (% of allocatable)", ["node"])
NODE_MEM = Gauge("healer_node_memory_percent", "Node memory usage (% of allocatable)", ["node"])
PODS_WATCHED = Gauge("healer_pods_watched", "Pods inspected in the last cycle")
CYCLES = Counter("healer_check_cycles_total", "Completed check cycles", ["result"])
CYCLE_SECONDS = Histogram("healer_check_duration_seconds", "Duration of a check cycle",
                          buckets=(0.1, 0.25, 0.5, 1, 2, 5, 10, 30))
LAST_CYCLE = Gauge("healer_last_cycle_timestamp_seconds", "Unix time of the last completed cycle")
NOTIFICATIONS = Counter("healer_notifications_total", "Notifications sent",
                        ["channel", "severity", "result"])
DRY_RUN = Gauge("healer_dry_run", "1 if the healer only reports and never changes the cluster")
