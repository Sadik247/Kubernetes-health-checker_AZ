from unittest.mock import patch

from healer.config import Config
from healer.notify import Notifier


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


def test_no_channels_means_no_send():
    n = Notifier(Config())
    assert n.channels == [] and n.send("info", "t", "b") is False


def test_channels_detected():
    cfg = Config(slack_webhook_url="https://hooks.slack.com/x", smtp_user="a@gmail.com",
                 smtp_password="p", alert_email_to="a@gmail.com")
    assert Notifier(cfg).channels == ["slack", "email"]


def test_deduplication_window():
    c = Clock()
    n = Notifier(Config(slack_webhook_url="https://hooks.slack.com/x", notify_dedup_seconds=600), clock=c)
    with patch.object(n, "_deliver"):
        assert n.send("warning", "t", "b", key="k") is True
        assert n.send("warning", "t", "b", key="k") is False
        c.t = 601
        assert n.send("warning", "t", "b", key="k") is True
