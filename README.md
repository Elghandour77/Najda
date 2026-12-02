# NAJDA · نجدة
**Agentic AI for road emergency response.** Team PixelByte, New Mansoura University. AI Summit 2026 Hackathon, Track 2.

A camera sees a fuel-tanker fire. Six AI agents confirm it, size the danger zone, propose the fastest ambulance and
fire units, wait for a human "go", then clear the road ahead of the units and guide nearby drivers to safe exits
with Egyptian-Arabic voice alerts. If the network fails, a BLE beacon on the ambulance keeps warning cars.

![architecture](docs/architecture.png)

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

Headless (no browser): `cd backend && python -m najda.runner --close-road`
Tests: `cd backend && python -m pytest`

## Repository
| Folder | What | Owner |
|---|---|---|
| `backend/najda/agents/` | detection, triage, dispatch, corridor, evacuation agents | Agents |
| `backend/najda/orchestrator.py` | LangGraph pipeline, human approval, re-planning, live loop | Agents |
| `backend/najda/sim.py`, `roads.py` | traffic simulation and road graph (synthetic or OpenStreetMap) | Simulation |
| `backend/najda/server.py` | FastAPI REST + WebSocket | Integration |
| `dashboard/` | React + MapLibre operations room | Frontend |
| `backend/najda/static/driver.html` | driver page in the simulation: `/driver` | Mobile |
| `backend/najda/static/cairo.html`, `live.py` | public app on the real Cairo map: search, routing, avoids live incidents: `/cairo` | Mobile |
| `firmware/` | ESP32 beacon (ambulance) + car unit that beeps offline | Hardware |
| `vision/` | YOLO camera runner + precision/recall evaluation | Vision |
| `docs/` | contract, architecture, team tasks, demo script | Everyone |

## Honest notes
- Time savings shown on the dashboard come from the traffic **simulation** and its stated assumptions.
- Without `ANTHROPIC_API_KEY` the system runs fully offline: verification uses YOLO-label rules and the agents' Arabic
  explanations use templates. With a key, Claude verifies frames and writes the explanations.
- Hazard radius for a burning tank truck follows ERG Guide 128 (800 m). Other radii are project defaults.
