from healer.policy import HealPolicy


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_cooldown_then_act_then_escalate():
    c = Clock()
    p = HealPolicy(cooldown=60, max_heals=3, window=600, clock=c)
    k = "CrashLoopBackOff:ns:Deployment/a"
    assert p.decide(k) == "act"
    p.record(k)
    c.t = 30
    assert p.decide(k) == "cooldown"
    c.t = 70
    assert p.decide(k) == "act"
    p.record(k)
    c.t = 140
    assert p.decide(k) == "act"
    p.record(k)
    c.t = 210
    assert p.decide(k) == "escalate"
    assert p.decide(k) == "escalated"
    assert k in p.escalated_keys()


def test_escalation_stays_until_resolved():
    c = Clock()
    p = HealPolicy(cooldown=0, max_heals=1, window=100, clock=c)
    k = "x"
    p.record(k)
    assert p.decide(k) == "escalate"
    c.t = 10_000                      # long after the window: still hands off
    assert p.decide(k) == "escalated"
    assert p.resolve(k) is True       # problem gone
    assert p.escalated_keys() == []
    assert p.decide(k) == "act"       # healing active again, fresh history
    assert p.resolve("never-escalated") is False


def test_keys_are_independent():
    c = Clock()
    p = HealPolicy(cooldown=60, max_heals=3, window=600, clock=c)
    p.record("a")
    assert p.decide("a") == "cooldown"
    assert p.decide("b") == "act"
