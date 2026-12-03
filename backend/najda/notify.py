"""Telegram notifications for the operations team.

Off unless both are set (in .env or the environment):
    TELEGRAM_BOT_TOKEN=123456:ABC...     (from @BotFather)
    TELEGRAM_CHAT_ID=-100...             (the ops group, or one person's chat id)

One message per status change of an incident, never more:
    verified          -> what the camera saw, confidence, location link (with the key frame if there is one)
    false_alarm       -> the commander dismissed it, nobody moved
    awaiting_approval -> the plan: zone radius, units, hospital. Approval stays on the dashboard.
    dispatched        -> the operator approved, units are moving
    on_scene          -> first unit arrived, with the time

Sending never blocks the commander or the simulation, and a Telegram error is logged and ignored.
"""
from __future__ import annotations

import asyncio
import base64
import logging
import os

import httpx

from .models import IncidentState, IncidentStatus

log = logging.getLogger("najda.notify")

HAZARD_AR = {
    "fuel_tanker_fire": "حريق تانك وقود",
    "vehicle_fire": "حريق عربية",
    "collision": "تصادم",
    "unknown": "حادثة غير محددة",
}
UNIT_AR = {"fire_truck": "مطافي", "ambulance": "إسعاف"}


def _maps(inc: IncidentState) -> str:
    return f"https://maps.google.com/?q={inc.lat:.5f},{inc.lon:.5f}"


def message_for(inc: IncidentState) -> str | None:
    """The text for the incident's current status, or None if this status is not announced."""
    head = f"نجدة | {inc.incident_id}"
    s = inc.status
    if s == IncidentStatus.verified or (s == IncidentStatus.triaged and inc.verdict):
        v = inc.verdict
        what = HAZARD_AR.get(v.hazard_type.value, "حادثة") if v else "حادثة"
        conf = f" — تأكيد {v.confidence:.0%}" if v and v.confidence else ""
        src = " (موديل الرؤية)" if v and v.source == "vision_model" else ""
        return f"{head}\n{what} على كاميرا {inc.camera_id}{conf}{src}\nالموقع: {_maps(inc)}"
    if s == IncidentStatus.false_alarm:
        return f"{head}\nإنذار كاذب على كاميرا {inc.camera_id}. الـ Commander رفضه ومحدش اتحرك."
    if s == IncidentStatus.awaiting_approval and inc.dispatch:
        units = "، ".join(f"{u.unit_id} ({UNIT_AR.get(u.unit_type.value, u.unit_type.value)})" for u in inc.dispatch.units)
        r = f"نطاق العزل {inc.triage.isolation_radius_m:.0f} م\n" if inc.triage else ""
        hosp = f"المستشفى: {inc.dispatch.hospital}\n" if inc.dispatch.hospital else ""
        return f"{head}\nالخطة جاهزة ومستنية موافقة المشغّل.\n{r}الوحدات: {units}\n{hosp}الموافقة من غرفة العمليات."
    if s == IncidentStatus.dispatched and inc.dispatch:
        eta = min((u.eta_s for u in inc.dispatch.units), default=0)
        return f"{head}\nالمشغّل وافق. الوحدات اتحركت، أول وصول متوقع خلال {eta / 60:.1f} دقيقة.\nممر الطوارئ والإخلاء شغالين."
    if s == IncidentStatus.on_scene:
        t = inc.metrics.actual_arrival_s if inc.metrics and inc.metrics.actual_arrival_s else None
        when = f" بعد {t / 60:.1f} دقيقة من الإنذار" if t else ""
        return f"{head}\nأول وحدة وصلت موقع الحادثة{when}."
    return None


class Telegram:
    def __init__(self, token: str | None, chat_id: str | None, timeout_s: float = 10.0):
        self.token, self.chat_id, self.timeout_s = token, chat_id, timeout_s
        self._sent: set[tuple[str, str]] = set()     # (incident_id, status) already announced
        self._tasks: set[asyncio.Task] = set()
        self.last_error: str | None = None

    @classmethod
    def from_env(cls) -> "Telegram":
        return cls(os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("NAJDA_TELEGRAM_BOT_TOKEN"),
                   os.getenv("TELEGRAM_CHAT_ID") or os.getenv("NAJDA_TELEGRAM_CHAT_ID"))

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.chat_id)

    def on_incident(self, inc: IncidentState | None) -> None:
        """Called on every incident update; sends at most one message per (incident, stage)."""
        if not self.enabled or inc is None:
            return
        stage = "confirmed" if inc.status in (IncidentStatus.verified, IncidentStatus.triaged) else inc.status.value
        key = (inc.incident_id, stage)
        if key in self._sent:
            return
        text = message_for(inc)
        if not text:
            return
        self._sent.add(key)
        photo = inc.detection.frame_jpeg_b64 if stage == "confirmed" else None
        try:
            task = asyncio.get_running_loop().create_task(self.send(text, photo))
        except RuntimeError:                          # no running loop (CLI): send now
            asyncio.run(self.send(text, photo))
            return
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def send(self, text: str, photo_b64: str | None = None) -> bool:
        base = f"https://api.telegram.org/bot{self.token}"
        try:
            async with httpx.AsyncClient(timeout=self.timeout_s) as c:
                if photo_b64:
                    r = await c.post(base + "/sendPhoto", data={"chat_id": self.chat_id, "caption": text[:1000]},
                                     files={"photo": ("frame.jpg", base64.b64decode(photo_b64), "image/jpeg")})
                else:
                    r = await c.post(base + "/sendMessage", data={"chat_id": self.chat_id, "text": text,
                                                                   "disable_web_page_preview": "true"})
            if r.status_code != 200:
                self.last_error = f"HTTP {r.status_code}: {r.text[:200]}"
                log.warning("telegram send failed: %s", self.last_error)
                return False
            self.last_error = None
            return True
        except Exception as e:                        # network down, bad token: never break the incident
            self.last_error = str(e)[:200]
            log.warning("telegram send failed: %s", self.last_error)
            return False
