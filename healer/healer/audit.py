"""Audit trail: every decision is written as one JSON line (stdout + file) and kept in memory for the API."""
from __future__ import annotations

import json
import logging
import os
import threading
from collections import deque
from datetime import datetime, timezone

log = logging.getLogger("healer.audit")


class AuditLog:
    def __init__(self, path: str, keep: int = 500):
        self.path = path
        self._recent: deque = deque(maxlen=keep)
        self._lock = threading.Lock()
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            self._load()
        except OSError as e:  # read-only FS in tests etc.
            log.warning("audit file disabled: %s", e)
            self.path = ""

    def _load(self) -> None:
        if not os.path.exists(self.path):
            return
        with open(self.path, encoding="utf-8") as f:
            for line in f:
                try:
                    self._recent.append(json.loads(line))
                except json.JSONDecodeError:
                    continue

    def write(self, **entry) -> dict:
        entry = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), **entry}
        line = json.dumps(entry, sort_keys=False)
        with self._lock:
            self._recent.append(entry)
            if self.path:
                try:
                    with open(self.path, "a", encoding="utf-8") as f:
                        f.write(line + "\n")
                except OSError as e:
                    log.warning("could not write audit file: %s", e)
        print("AUDIT " + line, flush=True)
        return entry

    def recent(self, limit: int = 100) -> list[dict]:
        with self._lock:
            return list(self._recent)[-limit:][::-1]
