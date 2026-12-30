"""Small HTTP server: /metrics for Prometheus, health probes, and a JSON + HTML view of the audit log."""
from __future__ import annotations

import html
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from prometheus_client import CONTENT_TYPE_LATEST, generate_latest


def make_handler(healer):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200) -> None:
            self._send(code, json.dumps(obj, indent=2, default=str).encode(), "application/json")

        def do_GET(self):  # noqa: N802
            url = urlparse(self.path)
            q = parse_qs(url.query)
            if url.path == "/metrics":
                self._send(200, generate_latest(), CONTENT_TYPE_LATEST)
            elif url.path == "/healthz":
                ok = healer.healthy()
                self._send(200 if ok else 503, b"ok" if ok else b"stale", "text/plain")
            elif url.path == "/readyz":
                ok = healer.ready
                self._send(200 if ok else 503, b"ready" if ok else b"starting", "text/plain")
            elif url.path == "/api/status":
                self._json(healer.status())
            elif url.path == "/api/actions":
                limit = int(q.get("limit", ["100"])[0])
                self._json(healer.audit.recent(limit))
            elif url.path == "/":
                self._send(200, render_index(healer).encode(), "text/html; charset=utf-8")
            else:
                self._send(404, b"not found", "text/plain")

        def log_message(self, *args):  # keep the pod log for audit lines only
            return

    return Handler


def render_index(healer) -> str:
    s = healer.status()
    nodes = "".join(
        f"<tr><td>{html.escape(n['name'])}</td><td class='{'ok' if n['ready'] else 'bad'}'>"
        f"{'Ready' if n['ready'] else 'NotReady'}</td><td>{'yes' if n['unschedulable'] else ''}</td>"
        f"<td>{n.get('cpu_percent', '')}</td><td>{n.get('memory_percent', '')}</td></tr>"
        for n in s["nodes"])
    issues = "".join(
        f"<tr><td class='{i['severity']}'>{i['severity']}</td><td>{html.escape(i['kind'])}</td>"
        f"<td>{html.escape(i['namespace'])}</td><td>{html.escape(i['workload'] or i['name'])}</td>"
        f"<td>{html.escape(i['detail'])}</td></tr>" for i in s["issues"]) or "<tr><td colspan=5>None</td></tr>"
    acts = "".join(
        f"<tr><td>{html.escape(a.get('time', ''))}</td><td>{html.escape(a.get('decision', ''))}</td>"
        f"<td>{html.escape(a.get('action', ''))}</td><td>{html.escape(a.get('namespace', ''))}</td>"
        f"<td>{html.escape(a.get('target', ''))}</td><td>{html.escape(a.get('result', ''))}</td>"
        f"<td>{html.escape(a.get('detail', ''))}</td></tr>" for a in healer.audit.recent(50))
    mode = "DRY-RUN (report only)" if s["dry_run"] else "ACTIVE (auto-healing on)"
    return f"""<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="refresh" content="15">
<title>K8s Health Checker</title><style>
body{{font-family:system-ui,sans-serif;margin:24px;color:#1f2328}}table{{border-collapse:collapse;width:100%;margin-bottom:24px}}
th,td{{border-bottom:1px solid #d0d7de;padding:6px 8px;text-align:left;font-size:14px;vertical-align:top}}
th{{background:#f6f8fa}}.ok{{color:#1a7f37}}.bad,.critical{{color:#cf222e;font-weight:600}}.warning{{color:#9a6700}}
.info{{color:#0969da}}small{{color:#656d76}}</style></head><body>
<h1>Kubernetes Health Checker</h1>
<p>Cluster <b>{html.escape(s['cluster'])}</b> · mode <b>{mode}</b> · last check <b>{html.escape(str(s['last_cycle']))}</b>
 · pods watched <b>{s['pods_watched']}</b> · notifications: <b>{', '.join(s['channels']) or 'none configured'}</b></p>
<h2>Nodes</h2><table><tr><th>Node</th><th>Status</th><th>Cordoned</th><th>CPU %</th><th>Memory %</th></tr>{nodes}</table>
<h2>Current issues</h2><table><tr><th>Severity</th><th>Problem</th><th>Namespace</th><th>Workload</th><th>Detail</th></tr>{issues}</table>
<h2>Audit log (latest 50)</h2><table><tr><th>Time (UTC)</th><th>Decision</th><th>Action</th><th>Namespace</th><th>Target</th><th>Result</th><th>Detail</th></tr>{acts}</table>
<small>JSON: <a href="/api/status">/api/status</a> · <a href="/api/actions">/api/actions</a> · <a href="/metrics">/metrics</a> · refreshes every 15 s</small>
</body></html>"""


def start_server(healer, port: int) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("0.0.0.0", port), make_handler(healer))
    threading.Thread(target=srv.serve_forever, name="http", daemon=True).start()
    return srv
