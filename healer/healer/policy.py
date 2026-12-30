"""Safety guards: cooldowns, escalation and a per-cycle action budget.

An auto-healer that keeps restarting the same broken workload forever only hides
the problem. After max_heals_per_workload attempts within heal_window_seconds the
workload is escalated to a human (critical notification) and left alone until the
problem is gone (resolve() is called when the issue no longer shows up).
"""
from __future__ import annotations

import time
from collections import defaultdict, deque


class HealPolicy:
    def __init__(self, cooldown: int, max_heals: int, window: int, clock=time.monotonic):
        self.cooldown = cooldown
        self.max_heals = max_heals
        self.window = window
        self.clock = clock
        self._history: dict[str, deque] = defaultdict(deque)
        self._escalated: dict[str, float] = {}

    def _trim(self, key: str, now: float) -> deque:
        h = self._history[key]
        while h and now - h[0] > self.window:
            h.popleft()
        return h

    def decide(self, key: str) -> str:
        """Return 'act', 'cooldown' or 'escalate' for a workload key."""
        now = self.clock()
        if key in self._escalated:
            return "escalated"              # handed to a human: hands off until resolved
        h = self._trim(key, now)
        if len(h) >= self.max_heals:
            self._escalated[key] = now
            return "escalate"
        if h and now - h[-1] < self.cooldown:
            return "cooldown"
        return "act"

    def record(self, key: str) -> None:
        self._history[key].append(self.clock())

    def heals_in_window(self, key: str) -> int:
        return len(self._trim(key, self.clock()))

    def resolve(self, key: str) -> bool:
        """The problem is gone: forget the escalation and the heal history. Returns True if it was escalated."""
        self._history.pop(key, None)
        return self._escalated.pop(key, None) is not None

    def escalated_keys(self) -> list[str]:
        return list(self._escalated)
