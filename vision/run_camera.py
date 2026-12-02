"""Stage 1 of detection: run YOLO on a road video and POST confirmed events to the NAJDA backend.

    pip install -r requirements.txt
    python run_camera.py --video clips/tanker_fire.mp4 --weights weights/fire_smoke.pt \
        --camera-id CAM-RR-24 --lat 30.1055 --lon 31.2272 --server http://localhost:8000

Weights: any YOLOv8/YOLO11 model trained on fire + smoke (search Hugging Face / Roboflow Universe
for "fire smoke yolov8"), plus the stock COCO model for 'truck'/'car'. Use --weights2 for the second one.
An event fires when fire/smoke is seen in `--min-hits` of the last `--window` sampled frames,
which removes one-frame flickers before the VLM even looks.
"""
import argparse
import base64
import collections
import time

import cv2
import httpx
from ultralytics import YOLO

HAZARD = {"fire", "smoke", "flame"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--weights", required=True, help="fire/smoke model")
    ap.add_argument("--weights2", default="yolov8n.pt", help="COCO model for vehicles")
    ap.add_argument("--camera-id", required=True)
    ap.add_argument("--lat", type=float, required=True)
    ap.add_argument("--lon", type=float, required=True)
    ap.add_argument("--server", default="http://localhost:8000")
    ap.add_argument("--every", type=int, default=5, help="analyse every Nth frame")
    ap.add_argument("--conf", type=float, default=0.45)
    ap.add_argument("--window", type=int, default=6)
    ap.add_argument("--min-hits", type=int, default=4)
    ap.add_argument("--show", action="store_true")
    a = ap.parse_args()

    hazard_model, coco = YOLO(a.weights), YOLO(a.weights2)
    cap = cv2.VideoCapture(a.video)
    hits = collections.deque(maxlen=a.window)
    i, sent = 0, False
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        i += 1
        if i % a.every:
            continue
        boxes = []
        for model in (hazard_model, coco):
            r = model.predict(frame, conf=a.conf, verbose=False)[0]
            for b in r.boxes:
                label = r.names[int(b.cls)].lower()
                if model is coco and label not in ("car", "truck", "bus"):
                    continue
                boxes.append({"label": label, "conf": round(float(b.conf), 3),
                              "bbox": [round(float(x), 1) for x in b.xyxy[0].tolist()]})
        hits.append(any(b["label"] in HAZARD for b in boxes))
        if a.show:
            for b in boxes:
                x1, y1, x2, y2 = map(int, b["bbox"])
                cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 0, 255) if b["label"] in HAZARD else (0, 255, 0), 2)
                cv2.putText(frame, f"{b['label']} {b['conf']:.2f}", (x1, y1 - 4), 0, 0.6, (255, 255, 255), 2)
            cv2.imshow("NAJDA camera", frame)
            if cv2.waitKey(1) == 27:
                break
        if not sent and sum(hits) >= a.min_hits:
            jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()
            payload = {"camera_id": a.camera_id, "lat": a.lat, "lon": a.lon, "ts": time.time(),
                       "boxes": boxes, "frame_jpeg_b64": base64.b64encode(jpg).decode()}
            r = httpx.post(f"{a.server}/api/detections", json=payload, timeout=10)
            print("event sent:", r.status_code, [b["label"] for b in boxes])
            sent = True
    cap.release()


if __name__ == "__main__":
    main()
