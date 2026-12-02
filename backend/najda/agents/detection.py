"""Detection + verification.

Stage 1 (fast, on the camera box): YOLO flags fire / smoke / crash -> POST /api/detections.
Stage 2 (here): a vision-language model looks at the key frame and confirms or rejects it.
That second look is what cuts false alarms (sunset glare, a truck's tail lights, dust).
Without an API key or a frame we fall back to a transparent rule on the YOLO labels.
"""
from __future__ import annotations

from ..models import HazardType, IncidentState, VlmVerdict
from . import Ctx

FIRE_LABELS = {"fire", "flame", "smoke"}
HEAVY_LABELS = {"truck", "tanker", "fuel_tanker"}
CRASH_LABELS = {"crash", "collision", "accident", "overturned"}


def rule_verdict(inc: IncidentState) -> VlmVerdict:
    d = inc.detection
    labels = {b.label.lower(): b.conf for b in d.boxes}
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
    desc = {
        HazardType.fuel_tanker_fire: "نار ودخان كثيف حوالين عربية نقل تقيلة، غالبًا تانك وقود.",
        HazardType.vehicle_fire: "نار طالعة من عربية على الطريق.",
        HazardType.collision: "تصادم بين عربيات على الطريق.",
        HazardType.unknown: "مفيش دليل واضح على حادثة.",
    }[ht]
    return VlmVerdict(confirmed=confirmed, hazard_type=ht, confidence=round(max(fire_conf, crash_conf), 2),
                      description_ar=desc, source="rule")


async def verify(ctx: Ctx, inc: IncidentState) -> VlmVerdict:
    d = inc.detection
    labels = [f"{b.label}:{b.conf:.2f}" for b in d.boxes]
    ar = {"fire": "نار", "smoke": "دخان", "flame": "لهب", "truck": "عربية نقل", "car": "عربية", "bus": "أتوبيس",
          "crash": "تصادم", "collision": "تصادم", "tanker": "تانك"}
    seen = "، ".join(f"{ar.get(b.label.lower(), b.label)} {b.conf:.0%}" for b in d.boxes) or "إشارة"
    await ctx.think("detection", f"الكاميرا {d.camera_id} لقطت: {seen}. ببعت الكادر للتأكيد.",
                    data={"camera_id": d.camera_id, "boxes": [b.model_dump() for b in d.boxes]})

    verdict = None
    if d.frame_jpeg_b64 and ctx.llm.online:
        verdict = await ctx.llm.verify_frame(d.frame_jpeg_b64, labels)
    if verdict is None:
        verdict = rule_verdict(inc)

    if verdict.confirmed:
        src = "موديل الرؤية" if verdict.source == "claude" else "قواعد الرصد"
        await ctx.think("verify", f"اتأكدت بثقة {verdict.confidence:.0%} ({src}): {verdict.description_ar}",
                        level="action", data=verdict.model_dump())
    else:
        await ctx.think("verify", f"إنذار كاذب: {verdict.description_ar} مش هنحرك حد.", level="warn",
                        data=verdict.model_dump())
    return verdict
