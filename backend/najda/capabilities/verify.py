"""Frame verification: is there really a fire / crash in front of this camera?

Two ways, and the result always says which one was used:
  * vision model  - the commander's LLM looks at the key frame and answers in strict JSON
  * rule          - a transparent rule on the detector's labels (no model key, or no frame)
"""
from __future__ import annotations

from ..llm import LLM
from ..models import DetectionIn, HazardType, VlmVerdict

FIRE_LABELS = {"fire", "flame", "smoke"}
HEAVY_LABELS = {"truck", "tanker", "fuel_tanker"}
CRASH_LABELS = {"crash", "collision", "accident", "overturned"}

DESC_AR = {
    HazardType.fuel_tanker_fire: "نار ودخان كثيف حوالين عربية نقل تقيلة، غالبًا تانك وقود.",
    HazardType.vehicle_fire: "نار طالعة من عربية على الطريق.",
    HazardType.collision: "تصادم بين عربيات على الطريق.",
    HazardType.unknown: "مفيش دليل واضح على حادثة.",
}

VISION_SYSTEM = (
    "You verify road-camera alerts for an emergency-response system in Egypt. Look only at the image. "
    "Answer ONLY with JSON: {\"confirmed\": bool, \"hazard_type\": \"fuel_tanker_fire\"|\"vehicle_fire\"|\"collision\"|\"unknown\", "
    "\"confidence\": number 0..1, \"description_ar\": \"one short Egyptian-Arabic sentence describing what you see\"}. "
    "confirmed=true only if you can see fire, heavy smoke or a crash on or next to a road. Glare, sunsets, brake lights, "
    "dust or fog are not incidents. Use fuel_tanker_fire only if a burning tanker or heavy truck is visible."
)


def rule_verdict(d: DetectionIn) -> VlmVerdict:
    labels: dict[str, float] = {}
    for b in d.boxes:                       # strongest box per label (several smoke boxes are common)
        labels[b.label.lower()] = max(b.conf, labels.get(b.label.lower(), 0.0))
    fire_conf = max([c for l, c in labels.items() if l in FIRE_LABELS] or [0.0])
    crash_conf = max([c for l, c in labels.items() if l in CRASH_LABELS] or [0.0])
    heavy = any(l in HEAVY_LABELS for l in labels)
    if d.hint_hazard:
        ht = d.hint_hazard
    elif fire_conf >= 0.5 and heavy:
        ht = HazardType.fuel_tanker_fire
    elif fire_conf >= 0.5:
        ht = HazardType.vehicle_fire
    elif crash_conf >= 0.5:
        ht = HazardType.collision
    else:
        ht = HazardType.unknown
    confirmed = ht != HazardType.unknown and max(fire_conf, crash_conf, 0.6 if d.hint_hazard else 0) >= 0.5
    return VlmVerdict(confirmed=confirmed, hazard_type=ht, confidence=round(max(fire_conf, crash_conf), 2),
                      description_ar=DESC_AR[ht], source="rule")


async def vision_verdict(llm: LLM, d: DetectionIn) -> VlmVerdict | None:
    if not d.frame_jpeg_b64:
        return None
    labels = ", ".join(f"{b.label} {b.conf:.2f}" for b in d.boxes) or "none"
    j = await llm.vision_json(VISION_SYSTEM, f"Detector labels on this frame: {labels}. Verify.", d.frame_jpeg_b64)
    if not j:
        return None
    ht = j.get("hazard_type", "unknown")
    try:
        return VlmVerdict(confirmed=bool(j.get("confirmed")),
                          hazard_type=HazardType(ht) if ht in HazardType._value2member_map_ else HazardType.unknown,
                          confidence=float(j.get("confidence", 0)),
                          description_ar=str(j.get("description_ar", "")), source="vision_model")
    except Exception:
        return None
