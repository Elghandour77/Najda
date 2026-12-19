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
