"""Telegram: one message per stage, in order, and nothing at all when it is not configured."""
import asyncio

from najda import notify
from najda.runner import run_headless


class Recorder(notify.Telegram):
    sent: list = []

    async def send(self, text, photo_b64=None):
        Recorder.sent.append(text)
        return True


def test_one_message_per_stage(monkeypatch):
    Recorder.sent = []
    monkeypatch.setattr(notify.Telegram, "from_env", classmethod(lambda cls: Recorder("t", "c")))
    orch, _ = asyncio.run(run_headless(180))
    msgs = Recorder.sent
    order = ["على كاميرا", "مستنية موافقة", "المشغّل وافق", "وصلت موقع الحادثة"]
    idx = [next(i for i, m in enumerate(msgs) if key in m) for key in order]
    assert idx == sorted(idx) and len(msgs) == 4, msgs
    assert all(orch.incident.incident_id in m for m in msgs)


def test_off_without_token(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    t = notify.Telegram.from_env()
    assert not t.enabled
    t.on_incident(None)          # no error, no network
