"""Real AI detection on real footage, rendered for the demo.

Runs YOLO on a road video, draws the boxes (clean, Apple-style labels), and saves:
  backend/najda/static/media/camera.mp4        annotated clip shown in the showcase camera panel
  backend/najda/static/media/camera_meta.json  the real detections + best key frame, used to trigger NAJDA

    pip install ultralytics opencv-python
    pip install https://github.com/ultralytics/CLIP/archive/refs/heads/main.zip   # for the open-vocabulary model (default)
    python vision/render_detection.py --video fire.mp4

Default model: YOLOE (open vocabulary, text prompts, no training). Zero-shot smoke scores are low (about 0.1-0.2),
which is exactly why NAJDA asks a vision-language model to confirm before anything moves, and why we fine-tune
on D-Fire for the final. Use --weights my_fire_model.pt for a fine-tuned fire/smoke model instead.
An alert is raised only when smoke/fire persists in at least 8 of the last 12 frames.
"""
import argparse
import base64
import json
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO

ROOT = Path(__file__).resolve().parents[1]
MEDIA = ROOT / "backend" / "najda" / "static" / "media"
COLORS = {"fire": (58, 69, 255), "smoke": (199, 199, 204), "truck": (255, 132, 10), "car": (250, 210, 100),
          "flame": (58, 69, 255), "bus": (255, 132, 10)}          # BGR, Apple system colours
HAZARD = {"fire", "flame", "smoke"}


def rounded_rect(img, p1, p2, color, thick, r=12):
    x1, y1 = p1; x2, y2 = p2
    r = max(2, min(r, (x2 - x1) // 3, (y2 - y1) // 3))
    for (a, b) in [((x1 + r, y1), (x2 - r, y1)), ((x1 + r, y2), (x2 - r, y2)), ((x1, y1 + r), (x1, y2 - r)), ((x2, y1 + r), (x2, y2 - r))]:
        cv2.line(img, a, b, color, thick, cv2.LINE_AA)
    for (cx, cy, a0) in [(x1 + r, y1 + r, 180), (x2 - r, y1 + r, 270), (x2 - r, y2 - r, 0), (x1 + r, y2 - r, 90)]:
        cv2.ellipse(img, (cx, cy), (r, r), a0, 0, 90, color, thick, cv2.LINE_AA)


def label(img, text, x, y, color):
    font, scale, th = cv2.FONT_HERSHEY_DUPLEX, 0.62, 1
    (w, h), _ = cv2.getTextSize(text, font, scale, th)
    y = max(y, h + 14)
    overlay = img.copy()
    cv2.rectangle(overlay, (x, y - h - 14), (x + w + 18, y), color, -1)
    cv2.addWeighted(overlay, 0.92, img, 0.08, 0, img)
    dark = sum(color) > 450
    cv2.putText(img, text, (x + 9, y - 8), font, scale, (0, 0, 0) if dark else (255, 255, 255), th, cv2.LINE_AA)


SOURCE_LABEL = "stock footage (Pexels) - detector test"
DISPLAY = {"smoke plume": "smoke", "black smoke": "smoke", "semi truck": "truck", "flames": "fire"}


def hud(img, frame_i, fps, persist, alert, camera_id, model_name):
    h, w = img.shape[:2]
    cv2.putText(img, f"NAJDA DETECTOR  |  {model_name}  |  open-vocabulary, no fine-tuning", (24, 40), cv2.FONT_HERSHEY_DUPLEX, 0.62, (255, 255, 255), 1, cv2.LINE_AA)
    t = frame_i / max(fps, 1)
    cv2.putText(img, f"{t:05.2f}s", (w - 110, 40), cv2.FONT_HERSHEY_DUPLEX, 0.7, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.putText(img, SOURCE_LABEL, (w - 20 - cv2.getTextSize(SOURCE_LABEL, cv2.FONT_HERSHEY_DUPLEX, 0.5, 1)[0][0], h - 28),
                cv2.FONT_HERSHEY_DUPLEX, 0.5, (200, 200, 200), 1, cv2.LINE_AA)
    cv2.putText(img, f"smoke/fire in {persist}/12 recent frames", (24, h - 64), cv2.FONT_HERSHEY_DUPLEX, 0.6, (230, 230, 230), 1, cv2.LINE_AA)
    if alert:
        cv2.putText(img, "ALERT SENT TO INCIDENT COMMANDER (needs confirmation)", (24, h - 28), cv2.FONT_HERSHEY_DUPLEX, 0.72, (58, 69, 255), 2, cv2.LINE_AA)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--weights", default="yoloe-11s-seg.pt")
    ap.add_argument("--classes", default="smoke plume,fire,semi truck,car")
    ap.add_argument("--conf", type=float, default=0.08, help="for smoke/fire; open-vocabulary scores are low")
    ap.add_argument("--conf-objects", type=float, default=0.35, help="for vehicles")
    ap.add_argument("--camera-id", default="CAM-RR-24")
    ap.add_argument("--max-seconds", type=float, default=20)
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--source-label", default="stock footage (Pexels) - detector test")
    a = ap.parse_args()
    global SOURCE_LABEL
    SOURCE_LABEL = a.source_label

    model = YOLO(a.weights)
    prompts = [c.strip() for c in a.classes.split(",")]
    if "world" in a.weights.lower():
        model.set_classes(prompts)
    elif "yoloe" in a.weights.lower():
        model.set_classes(prompts, model.get_text_pe(prompts))
    model_name = Path(a.weights).stem.upper()
    history: list[bool] = []
    alert_t = None
    cap = cv2.VideoCapture(a.video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    MEDIA.mkdir(parents=True, exist_ok=True)
    out_path, writer = MEDIA / "camera.mp4", None
    best = {"score": -1}
    smooth: dict[str, np.ndarray] = {}          # light smoothing so boxes don't jitter between frames
    i = 0
    while True:
        ok, frame = cap.read()
        if not ok or i / fps > a.max_seconds:
            break
        h0, w0 = frame.shape[:2]
        scale = a.width / w0
        frame = cv2.resize(frame, (a.width, int(h0 * scale)))
        if writer is None:
            writer = cv2.VideoWriter(str(out_path.with_suffix(".tmp.mp4")), cv2.VideoWriter_fourcc(*"mp4v"), fps, (frame.shape[1], frame.shape[0]))
        raw_frame = frame.copy()                 # the vision model gets the raw frame, without our boxes
        r = model.predict(frame, conf=a.conf, verbose=False)[0]
        boxes, n_hazard = [], 0
        for b in r.boxes:
            name = DISPLAY.get(r.names[int(b.cls)].lower(), r.names[int(b.cls)].lower())
            if name not in HAZARD and float(b.conf) < a.conf_objects:
                continue
            xyxy = b.xyxy[0].cpu().numpy()
            key = f"{name}{len([x for x in boxes if x['label'] == name])}"
            smooth[key] = xyxy if key not in smooth else 0.6 * smooth[key] + 0.4 * xyxy
            x1, y1, x2, y2 = smooth[key].astype(int)
            conf = float(b.conf)
            color = COLORS.get(name, (255, 255, 255))
            rounded_rect(frame, (x1, y1), (x2, y2), color, 3)
            label(frame, f"{name} {conf:.2f}", x1, y1 - 4, color)
            boxes.append({"label": name, "conf": round(conf, 3), "bbox": [int(x1), int(y1), int(x2), int(y2)]})
            n_hazard += name in HAZARD
        history = (history + [n_hazard > 0])[-12:]
        persist = sum(history)
        if alert_t is None and persist >= 8:
            alert_t = round(i / fps, 2)
        hud(frame, i, fps, persist, alert_t is not None, a.camera_id, model_name)
        score = sum(x["conf"] for x in boxes if x["label"] in HAZARD)
        if score > best["score"]:
            raw = cv2.imencode(".jpg", raw_frame, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()
            best = {"score": score, "boxes": boxes, "frame_jpeg_b64": base64.b64encode(raw).decode(), "t": round(i / fps, 2)}
        writer.write(frame)
        i += 1
    cap.release()
    if writer is None:
        raise SystemExit("could not read the video")
    writer.release()
    # re-encode to H.264 so browsers can play it
    import shutil
    import subprocess
    ff = "ffmpeg" if shutil.which("ffmpeg") else __import__("imageio_ffmpeg").get_ffmpeg_exe()
    subprocess.run([ff, "-y", "-loglevel", "error", "-i", str(out_path.with_suffix(".tmp.mp4")), "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-an", str(out_path)], check=True)
    out_path.with_suffix(".tmp.mp4").unlink(missing_ok=True)
    meta = {"annotated": True, "camera_id": a.camera_id, "model": a.weights, "prompts": prompts, "alert_t": alert_t,
            "best_t": best.get("t"),
            "boxes": best.get("boxes", []), "frame_jpeg_b64": best.get("frame_jpeg_b64")}
    (MEDIA / "camera_meta.json").write_text(json.dumps(meta))
    (MEDIA / "camera.json").write_text(json.dumps({"annotated": True}))
    print(f"saved {out_path} ({i} frames). best frame at {best.get('t')} s:",
          ", ".join(f"{b['label']} {b['conf']:.2f}" for b in best.get("boxes", [])) or "no detections")


if __name__ == "__main__":
    main()
