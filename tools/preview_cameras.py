"""Live preview of the cameras at recording resolution, without the robot and without recording.

Run from your own terminal (it needs macOS camera permission):
    python tools/preview_cameras.py          # top=1, wrist=0
    python tools/preview_cameras.py 1        # only camera 1

A Rerun window opens with each camera's live view at 640x480, the same crop that
lerobot-record stores. A grid overlay (thirds) on the top view helps you frame it. Ctrl+C to quit.
"""

import sys
import time

import cv2
import rerun as rr

NAMES = {1: "top", 0: "wrist"}
indices = [int(a) for a in sys.argv[1:]] or [1, 0]

caps = {}
for i in indices:
    cap = cv2.VideoCapture(i)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    cap.set(cv2.CAP_PROP_FPS, 30)
    if not cap.isOpened():
        sys.exit(f"Could not open camera {i} (camera permission? wrong index?)")
    caps[i] = cap

rr.init("camera_preview", spawn=True)
print("Preview running in the Rerun window. Ctrl+C to stop.")
try:
    while True:
        for i, cap in caps.items():
            ok, frame = cap.read()
            if not ok:
                continue
            frame = cv2.resize(frame, (640, 480))
            if NAMES.get(i) == "top":
                for x in (213, 427):
                    cv2.line(frame, (x, 0), (x, 479), (255, 255, 255), 1)
                for y in (160, 320):
                    cv2.line(frame, (0, y), (639, y), (255, 255, 255), 1)
            rr.log(NAMES.get(i, f"cam{i}"), rr.Image(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
        time.sleep(1 / 30)
except KeyboardInterrupt:
    pass
finally:
    for cap in caps.values():
        cap.release()
