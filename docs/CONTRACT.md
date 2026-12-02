# Contract: everything that crosses a boundary
Source of truth: `backend/najda/models.py`. Coordinates are `[lon, lat]` unless a field is called `lat`/`lon`.

## WebSocket `/ws`
`?role=dashboard` receives:
| type | payload |
|---|---|
| `hello` | `state`: same as GET /api/state |
| `sim.tick` (5 Hz) | `t`, `network_down`, `vehicles[]`: `{id, kind, lon, lat, heading, state, is_phone}` |
| `agent.thought` | `thought`: `{id, ts, agent, text_ar, level, data}` |
| `incident.update` | `incident`: IncidentState |
| `alert` | `alert`: `{id, vehicle_id, kind, text_ar, unit_id, distance_m, exit_name, channel}` |
| `reset` | – |

`?role=vehicle&vehicle_id=phone-1` receives only `hello` and its own `alert`s.
Clients may send `{"type":"operator.approve"}`, `{"type":"operator.close_road","lat":..,"lon":..}`,
`{"type":"operator.network","down":true}`, `{"type":"scenario.trigger"}`.

## REST
| method | path | body |
|---|---|---|
| GET | /api/health, /api/map, /api/state | – |
| POST | /api/scenario/trigger | – |
| POST | /api/detections | DetectionIn `{camera_id, lat, lon, boxes[{label,conf,bbox}], frame_jpeg_b64?}` |
| POST | /api/operator/approve | – |
| POST | /api/operator/close_road | `{lat, lon}` |
| POST | /api/operator/network | `{down}` |
| POST | /api/sim/speed | `{speed}` 0.25–8 |
| POST | /api/reset | – |
| GET / POST / DELETE | /api/live/incidents | POST `{lat, lon, hazard_type?}` → incident with `zone` ring (real map) |
| POST | /api/live/position | `{id, lat, lon, heading?}` from phones in Cairo mode |
| GET | /api/live/positions | phones seen in the last 60 s |

## Incident status flow
`detected → verified → triaged → awaiting_approval → dispatched → on_scene` (or `verified → false_alarm`).

## BLE beacon
Manufacturer data, company `0xFFFF`: `4E 4A 44 <type> <counter>` ("NJD", 1 ambulance / 2 fire truck).
