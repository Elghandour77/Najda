from fastapi.testclient import TestClient

from najda.server import app


def test_api_and_ws_smoke():
    with TestClient(app) as c:
        assert c.get("/api/health").json()["ok"]
        m = c.get("/api/map").json()
        assert m["edges"] and any(p["kind"] == "hospital" for p in m["pois"])
        with c.websocket_connect("/ws?role=dashboard") as ws:
            assert ws.receive_json()["type"] == "hello"
            assert c.post("/api/scenario/trigger").json()["ok"]
            seen = set()
            for _ in range(60):
                msg = ws.receive_json()
                seen.add(msg["type"])
                if {"sim.tick", "agent.thought", "incident.update"} <= seen:
                    break
            assert {"sim.tick", "agent.thought", "incident.update"} <= seen
        assert c.post("/api/reset").json()["ok"]


def test_driver_page_and_vehicle_socket():
    with TestClient(app) as c:
        r = c.get("/driver")
        assert r.status_code == 200 and "نجدة" in r.text
        with c.websocket_connect("/ws?role=vehicle&vehicle_id=phone-1") as ws:
            assert ws.receive_json() == {"type": "hello", "vehicle_id": "phone-1"}


def test_live_incidents_on_real_map():
    with TestClient(app) as c:
        c.delete("/api/live/incidents")
        r = c.post("/api/live/incidents", json={"lat": 30.0444, "lon": 31.2357}).json()
        assert r["radius_m"] == 800 and r["severity"] == 5 and len(r["zone"]) > 20
        assert len(c.get("/api/live/incidents").json()) == 1
        assert c.post("/api/live/position", json={"id": "me", "lat": 30.05, "lon": 31.24}).json()["ok"]
        assert c.get("/api/live/positions").json()[0]["id"] == "me"
        assert c.delete("/api/live/incidents").json()["ok"]
