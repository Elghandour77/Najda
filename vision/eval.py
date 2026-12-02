"""The numbers slide: precision / recall of YOLO alone vs YOLO + VLM confirmation.

Folder layout:
    eval_clips/positive/*.mp4   (real fire / smoke / crash on a road)
    eval_clips/negative/*.mp4   (normal traffic, sunset glare, dust, brake lights, ...)

    python eval.py --clips eval_clips --weights weights/fire_smoke.pt            # YOLO only
    ANTHROPIC_API_KEY=... python eval.py --clips eval_clips --weights ... --vlm  # + Claude check

Prints a markdown table you can paste into the proposal and the video.
"""
import argparse
import base64
import json
import os
import re
from pathlib import Path

import cv2
from ultralytics import YOLO

HAZARD = {"fire", "smoke", "flame"}
PROMPT = ('You verify road-camera alerts. Reply ONLY JSON {"confirmed": bool}. '
          "confirmed=true only if you can see fire, heavy smoke, or a crash on the road.")


def yolo_flags(model, path, conf, every=5, window=6, min_hits=4):
    cap, hits, i, frame_hit = cv2.VideoCapture(str(path)), [], 0, None
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        i += 1
        if i % every:
            continue
        r = model.predict(frame, conf=conf, verbose=False)[0]
        hit = any(r.names[int(b.cls)].lower() in HAZARD for b in r.boxes)
        hits = (hits + [hit])[-window:]
        if sum(hits) >= min_hits:
            frame_hit = frame
            break
    cap.release()
    return frame_hit


def vlm_confirms(client, model_name, frame) -> bool:
    jpg = base64.b64encode(cv2.imencode(".jpg", frame)[1].tobytes()).decode()
    msg = client.messages.create(model=model_name, max_tokens=50, system=PROMPT, messages=[{"role": "user", "content": [
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": jpg}},
        {"type": "text", "text": "Verify."}]}])
    text = "".join(b.text for b in msg.content if b.type == "text")
    m = re.search(r"\{.*\}", text, re.S)
    return bool(m and json.loads(m.group(0)).get("confirmed"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clips", required=True)
    ap.add_argument("--weights", required=True)
    ap.add_argument("--conf", type=float, default=0.45)
    ap.add_argument("--vlm", action="store_true")
    ap.add_argument("--model", default=os.getenv("NAJDA_LLM_MODEL", "claude-sonnet-5-5"))
    a = ap.parse_args()
    model = YOLO(a.weights)
    client = None
    if a.vlm:
        from anthropic import Anthropic
        client = Anthropic()

    rows = {"yolo": [0, 0, 0, 0], "yolo+vlm": [0, 0, 0, 0]}   # tp, fp, fn, tn
    for label in ("positive", "negative"):
        for clip in sorted(Path(a.clips, label).glob("*.mp4")):
            frame = yolo_flags(model, clip, a.conf)
            y = frame is not None
            v = y and (vlm_confirms(client, a.model, frame) if client else True)
            for name, pred in (("yolo", y), ("yolo+vlm", v)):
                idx = (0 if pred else 2) if label == "positive" else (1 if pred else 3)
                rows[name][idx] += 1
            print(f"{label:8} {clip.name:30} yolo={y} vlm={v if client else '-'}")

    print("\n| Pipeline | Precision | Recall | False alarms |\n|---|---|---|---|")
    for name, (tp, fp, fn, tn) in rows.items():
        if name == "yolo+vlm" and not client:
            continue
        p = tp / (tp + fp) if tp + fp else 0
        r = tp / (tp + fn) if tp + fn else 0
        print(f"| {name} | {p:.0%} | {r:.0%} | {fp} of {fp + tn} |")


if __name__ == "__main__":
    main()
