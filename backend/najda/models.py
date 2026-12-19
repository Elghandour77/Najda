"""Shared data contract for NAJDA.

Everything that crosses a boundary (backend <-> dashboard, backend <-> driver app,
vision runner -> backend) is defined here. If you change a model, update
docs/CONTRACT.md in the same commit.

Coordinates in every payload are [lon, lat] (GeoJSON order) unless a field is
explicitly named `lat` / `lon`.
"""
from __future__ import annotations

import time
import uuid
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


def now() -> float:
    return time.time()


# --------------------------------------------------------------------------- #
# Enums
# --------------------------------------------------------------------------- #
class HazardType(str, Enum):
    fuel_tanker_fire = "fuel_tanker_fire"
    vehicle_fire = "vehicle_fire"
    collision = "collision"
    unknown = "unknown"


class IncidentStatus(str, Enum):
    detected = "detected"            # vision fired
    verified = "verified"            # VLM confirmed
    false_alarm = "false_alarm"      # VLM rejected
    triaged = "triaged"              # severity + hazard zone known
    awaiting_approval = "awaiting_approval"  # dispatch plan ready, waiting for human
    dispatched = "dispatched"        # units moving, corridor + evacuation live
    on_scene = "on_scene"            # first unit arrived


class UnitType(str, Enum):
    ambulance = "ambulance"
    fire_truck = "fire_truck"


class AlertKind(str, Enum):
    yield_right = "yield_right"      # make way for emergency vehicle
    evacuate = "evacuate"            # leave via exit X
    hazard_ahead = "hazard_ahead"    # generic warning


# Who wrote a line in the dashboard's activity feed.
#   detector   - the YOLO camera model (perception, not an agent)
#   commander  - the Incident Commander, the one LLM agent (its own words and its tool calls)
#   tool       - the result a tool returned to the commander
#   corridor / evacuation - the two real-time controllers (deterministic, every second, no LLM)
#   operator   - the human in the operations room
#   system     - the platform itself (network state, resets, errors)
#   hardware   - the ESP32 SMS alerter (firmware/najda_sms_alert), reporting what it sent
#   rf         - the Bluetooth in-car unit (rf/tools/laptop_car_unit.py), reporting its warnings
AgentName = Literal["detector", "commander", "tool", "corridor", "evacuation", "operator", "system",
                    "hardware", "rf"]


# --------------------------------------------------------------------------- #
# Detection (vision runner -> backend)
# --------------------------------------------------------------------------- #
class YoloBox(BaseModel):
    label: str                       # "fire" | "smoke" | "car" | "truck" ...
    conf: float
    bbox: list[float] = Field(default_factory=list)  # x1,y1,x2,y2 in pixels


class DetectionIn(BaseModel):
    camera_id: str
    lat: float
    lon: float
    ts: float = Field(default_factory=now)
    boxes: list[YoloBox] = Field(default_factory=list)
    frame_jpeg_b64: str | None = None  # key frame for VLM verification
    hint_hazard: HazardType | None = None  # scripted scenarios may pass this


class VlmVerdict(BaseModel):
    confirmed: bool
    hazard_type: HazardType = HazardType.unknown
    confidence: float = 0.0
    description_ar: str = ""
    source: Literal["vision_model", "rule"] = "rule"


# --------------------------------------------------------------------------- #
# Incident state (the single object all agents read/write)
# --------------------------------------------------------------------------- #
class Wind(BaseModel):
    from_deg: float = 315.0          # meteorological: direction wind comes FROM
    speed_ms: float = 4.0


class Triage(BaseModel):
    hazard_type: HazardType
    severity: int                    # 1..5
    isolation_radius_m: float
    wind: Wind
    hazard_zone: list[list[float]]   # polygon ring [[lon,lat], ...]
    required_units: dict[UnitType, int]
    rule_source: str                 # where the radius came from
    reasoning_ar: str = ""


class UnitAssignment(BaseModel):
    unit_id: str
    unit_type: UnitType
    station: str
    eta_s: float
    route: list[list[float]]         # [[lon,lat], ...]
    arrived: bool = False


class Dispatch(BaseModel):
    units: list[UnitAssignment]
    hospital: str | None = None
    approved: bool = False
    approved_at: float | None = None


class Metrics(BaseModel):
    """Simulation numbers shown in the demo. Always labelled as simulation."""
    baseline_report_delay_s: float   # assumption, see config
    najda_detect_to_dispatch_s: float
    baseline_travel_s: float
    najda_travel_s: float
    baseline_total_s: float
    najda_total_s: float
    actual_arrival_s: float | None = None


class AgentThought(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    ts: float = Field(default_factory=now)
    agent: AgentName
    text_ar: str
    level: Literal["info", "action", "warn"] = "info"
    kind: Literal["say", "tool_call", "tool_result", "event"] = "say"
    data: dict = Field(default_factory=dict)


class IncidentState(BaseModel):
    incident_id: str = Field(default_factory=lambda: "INC-" + uuid.uuid4().hex[:6].upper())
    status: IncidentStatus = IncidentStatus.detected
    created_at: float = Field(default_factory=now)
    lat: float
    lon: float
    camera_id: str
    detection: DetectionIn
    verdict: VlmVerdict | None = None
    triage: Triage | None = None
    dispatch: Dispatch | None = None
    metrics: Metrics | None = None
    corridor_notified: list[str] = Field(default_factory=list)
    evacuated: list[str] = Field(default_factory=list)
    closed_roads: list[list[list[float]]] = Field(default_factory=list)  # list of [[lon,lat],[lon,lat]]


# --------------------------------------------------------------------------- #
# Alerts (backend -> driver app)
# --------------------------------------------------------------------------- #
class Alert(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    ts: float = Field(default_factory=now)
    vehicle_id: str
    kind: AlertKind
    text_ar: str                     # what the phone says out loud
    unit_id: str | None = None
    distance_m: float | None = None
    exit_name: str | None = None
    channel: Literal["network", "ble"] = "network"


# --------------------------------------------------------------------------- #
# Live vehicle snapshot (backend -> dashboard, 5 Hz)
# --------------------------------------------------------------------------- #
class VehicleSnap(BaseModel):
    id: str
    kind: Literal["car", "tanker", "ambulance", "fire_truck"]
    lon: float
    lat: float
    heading: float
    state: Literal["normal", "yielding", "evacuating", "queued", "burning",
                   "responding", "on_scene", "idle"]
    is_phone: bool = False
    path: list[list[float]] | None = None   # route ahead (evacuating cars, phones, responding units) for the map
