# NAJDA · نجدة
**Agentic AI for road emergency response.** Team PixelByte, New Mansoura University. AI Summit 2026 Hackathon, Track 2.

A YOLO detector on a road camera sees smoke or fire and wakes the **Incident Commander**: one LLM agent that acts only
through tools. It verifies the frame with a vision model, sizes the danger zone from ERG 2024 and live wind, ranks units
and hospitals on the real road graph, and proposes a dispatch that a **human must approve**. Two real-time controllers
(no LLM, every second) then clear the road ahead of the units and send cars heading into the zone to a safe exit, with
Egyptian-Arabic voice alerts. If the network fails, a BLE beacon on each unit keeps warning nearby cars.

**What is an agent here, precisely:** one LLM agent (`commander.py`) with 11 tools (`tools.py`). The detector is a
perception model, and the corridor and evacuation controllers are deterministic code. Safety rules live in the tools.

![architecture](docs/architecture.png)

**Web demo (no install):** https://elghandour77.github.io/Najda/ — the real operations-room dashboard replaying one
recorded run with Gemini 3.5 Flash as the commander (`video/record_replay.py`). Press **تشغيل السيناريو**, wait for the
plan, press **موافقة على الإرسال**. Every step plays at its recorded time; after approval the simulation runs ×3.
Closing a road and cutting the network need the live version below.

## Model key
Put one key in `najda/.env` (never commit it): `GEMINI_API_KEY=...` (free at aistudio.google.com) or `ANTHROPIC_API_KEY=...`.
Without a key the commander runs a scripted policy that calls the same tools, and the dashboard says so.
Windows: `setup_windows.bat` (install + key check + real roads), then `record_demo.bat` (records the demo clips).

## Telegram alerts (optional)
Add a bot from @BotFather and the ops group's chat id to `najda/.env`:
```
TELEGRAM_BOT_TOKEN=123456:ABC...
TELEGRAM_CHAT_ID=-100...
```
Test it: `cd backend && python scripts/check_telegram.py`. During an incident the group gets one message per stage:
confirmed (with the camera frame and a map link), false alarm, plan waiting for approval, approved, first unit on scene.
Approval itself stays in the operations room. Code: `backend/najda/notify.py`.

## Run the demo (2 minutes)
Needs Python 3.11+ and Node 18+.
```bash
./run.sh            # Windows: run.bat
```
Open http://localhost:5173 → **▶ تشغيل السيناريو** → **✓ موافقة على الإرسال** → watch.
Try **⛔ قفل طريق** (then click a road on the ambulance's way) and **📡 قطع الشبكة**.

**Phones:** same Wi-Fi as the laptop, open `http://<laptop-ip>:8000/driver`, pick phone-1 or phone-2, tap ابدأ القيادة. The phone speaks the alerts.

**Cairo mode (real map):** open `http://<laptop-ip>:8000/cairo`. Search a destination anywhere in Egypt, get the fastest
route (OpenStreetMap + OSRM), and NAJDA re-routes you around any live incident zone with a voice alert.
- No GPS? Tap the map to set your position, or switch on **قيادة تجريبية** to drive along the route on screen.
- **اعمل حادثة تجريبية على طريقي** drops a tanker fire 1.2 km ahead of you to show the re-route.
- Phone GPS only works over https. For a real drive: `npx localtunnel --port 8000` (or `cloudflared tunnel --url http://localhost:8000`)
  and open the https link + `/cairo` on the phone.
- Operators can add live incidents: `POST /api/live/incidents {"lat":..,"lon":..}`.

`run.sh` / `run.bat` use the real Ring Road map in `backend/data/real_road.graphml` (© OpenStreetMap contributors, ODbL),
built with `backend/scripts/build_real_road.py`.

Headless (no browser): `cd backend && python -m najda.runner --close-road`
Tests: `cd backend && python -m pytest`

## Repository
| Folder | What | Owner |
|---|---|---|
| `backend/najda/commander.py` | the Incident Commander: LangGraph tool-calling loop + scripted fallback | Agent |
| `backend/najda/tools.py`, `capabilities/` | the 11 tools and the safety checks inside them | Agent |
| `backend/najda/llm.py` | Gemini (OpenAI-compatible) and Claude back-ends | Agent |
| `backend/najda/corridor.py`, `evacuation.py` | the two real-time controllers (no LLM) | Controllers |
| `backend/najda/orchestrator.py` | events, human approval, dispatch execution, 1 Hz controller loop | Integration |
| `backend/najda/sim.py`, `roads.py` | traffic simulation and road graph (synthetic or OpenStreetMap) | Simulation |
| `backend/najda/server.py` | FastAPI REST + WebSocket | Integration |
| `dashboard/` | React + MapLibre operations room | Frontend |
| `backend/najda/static/driver.html` | driver page in the simulation: `/driver` | Mobile |
| `backend/najda/static/cairo.html`, `live.py` | public app on the real Cairo map: search, routing, avoids live incidents: `/cairo` | Mobile |
| `rf/` | NAJDA-RF: ESP32 beacon (ambulance) + in-car unit that warns offline, with its ML model and measurement tools ([rf/README.md](rf/README.md)) | Hardware |
| `vision/` | YOLO camera runner + precision/recall evaluation | Vision |
| `docs/` | contract, architecture, team tasks, demo script | Everyone |

## Honest notes
- Time savings shown on the dashboard come from the traffic **simulation** and its stated assumptions.
- Without a model key the commander runs a scripted policy (same tools, fixed order); verification then uses a rule on
  the YOLO labels. The dashboard always shows which mode is running.
- The detector is zero-shot YOLOE today; smoke scores on our test clip were 0.1-0.7. Fine-tuning on D-Fire is planned.
- Hazard radius for a burning tank truck follows ERG Guide 128 (800 m). Other radii are project defaults.
