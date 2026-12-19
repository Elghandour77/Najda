"""ESP32 SMS alerter endpoints: token, approval gate, once per incident, input checks."""
import time

import pytest
from fastapi.testclient import TestClient

from najda import server

TOKEN = "test-token-0123456789abcdef"
H = {"X-Najda-Token": TOKEN}


@pytest.fixture
def c(monkeypatch):
    monkeypatch.setenv("NAJDA_HW_TOKEN", TOKEN)
    server._HW_SMS_DONE.clear()
    with TestClient(server.app) as client:
        client.post("/api/reset")
        yield client


def wait_status(c, wanted, secs=40):
    for _ in range(secs * 4):
        inc = c.get("/api/state").json()["incident"]
        if inc and inc["status"] in wanted:
            return inc
        time.sleep(0.25)
    raise AssertionError(f"incident never reached {wanted}")


def test_off_without_token_and_refuses_bad_token(c, monkeypatch):
    assert c.get("/api/hardware/alert").status_code == 401
    assert c.get("/api/hardware/alert", headers={"X-Najda-Token": "wrong"}).status_code == 401
    monkeypatch.setenv("NAJDA_HW_TOKEN", "")
    assert c.get("/api/hardware/alert", headers=H).status_code == 503
    assert c.post("/api/hardware/sms_alert_sent", json={"manual": True}, headers=H).status_code == 503


def test_only_after_human_approval_and_only_once(c):
    assert c.get("/api/hardware/alert", headers=H).text == ""
    c.post("/api/scenario/trigger")
    inc = wait_status(c, {"awaiting_approval"})
    assert c.get("/api/hardware/alert", headers=H).text == ""        # detected, not approved: no SMS
    c.post("/api/operator/approve")
    wait_status(c, {"dispatched", "on_scene"})
    assert c.get("/api/hardware/alert", headers=H).text == inc["incident_id"]
    r = c.post("/api/hardware/sms_alert_sent", headers=H,
               json={"incident_id": inc["incident_id"], "sent": 6, "total": 7})
    assert r.status_code == 200
    assert c.get("/api/hardware/alert", headers=H).text == ""        # a rebooted board will not text again
    t = [x for x in c.get("/api/state").json()["thoughts"] if x["agent"] == "hardware"]
    assert t and "6 من 7" in t[-1]["text_ar"]


def test_rejects_bad_reports(c):
    post = lambda body: c.post("/api/hardware/sms_alert_sent", headers=H, json=body).status_code
    assert post({"incident_id": "INC-NOPE00", "sent": 1, "total": 1}) == 409      # not the live incident
    assert post({"incident_id": '"},"x":"', "sent": 1, "total": 1}) == 409
    assert post({"sent": 5, "total": 2, "manual": True}) == 422
    assert post({"sent": -1, "total": 2, "manual": True}) == 422
    assert post({"sent": 1, "total": 10**6, "manual": True}) == 422
    assert post({"sent": 2, "total": 2, "manual": True}) == 200


def test_rf_alert_lines(c):
    post = lambda body, h=H: c.post("/api/hardware/rf_alert", headers=h, json=body).status_code
    assert post({"level": "danger", "id": 1, "dist": 15}, {"X-Najda-Token": "nope"}) == 401
    assert post({"level": "boom"}) == 422
    assert post({"level": "danger", "id": 1, "dist": 99999}) == 422
    assert post({"level": "caution", "vehicle": "ambulance", "id": 1, "dist": 40}) == 200
    assert post({"level": "danger", "vehicle": "ambulance", "id": 1, "dist": 10}) == 200
    t = [x for x in c.get("/api/state").json()["thoughts"] if x["agent"] == "rf"]
    assert len(t) == 2 and "10 متر" in t[-1]["text_ar"]


def test_car_unit_reporter_posts(monkeypatch):
    """laptop_car_unit.najda_reporter sends the int level as a word, with the token header."""
    import importlib.util, json, sys, types, threading
    from pathlib import Path
    root = Path(__file__).resolve().parents[2] / "rf" / "tools"
    sys.path.insert(0, str(root))
    spec = importlib.util.spec_from_file_location("lcu", root / "laptop_car_unit.py")
    lcu = importlib.util.module_from_spec(spec); spec.loader.exec_module(lcu)
    sent = []
    class FakeResp:
        def close(self): pass
    def fake_urlopen(req, timeout=0):
        sent.append((req.full_url, req.headers.get("X-najda-token"), json.loads(req.data)))
        return FakeResp()
    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setenv("NAJDA_HW_TOKEN", TOKEN)
    monkeypatch.setattr(threading, "Thread", lambda target, daemon: types.SimpleNamespace(start=target))
    send = lcu.najda_reporter()
    send({"level": 2, "vehicle": "ambulance", "id": 1, "dist": 15})
    assert sent == [("http://127.0.0.1:8000/api/hardware/rf_alert", TOKEN,
                     {"level": "danger", "vehicle": "ambulance", "id": 1, "dist": 15})]
