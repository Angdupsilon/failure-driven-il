"""Record the overhead (top) and front RealSense colour streams to mp4 until Ctrl+C.

Runs on the control PC beside `pickplace.py eval`, in a second terminal:
    /usr/bin/python3 record_cams.py --out videos/eval_1
Writes <out>_top.mp4 and <out>_front.mp4 (MPEG-4 Part 2, 640x480, 30 fps). Each frame
carries the wall-clock time in the same format as runs.log, so a trial in the video can be
matched to its log line. Touches only the cameras, never the robot. Runs at low priority so
it cannot slow the robot's control loop.
"""
import argparse
import os
import threading
import time

import cv2

CAMS = {
    "top": "/dev/v4l/by-path/pci-0000:00:14.0-usb-0:2.4:1.3-video-index0",
    "front": "/dev/v4l/by-path/pci-0000:00:14.0-usb-0:1:1.3-video-index0",
}
W, H, FPS = 640, 480, 30


def record(name, dev, path, stop, counts):
    cap = cv2.VideoCapture(dev, cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, W)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, H)
    cap.set(cv2.CAP_PROP_FPS, FPS)
    if not cap.isOpened():
        print(f"{name}: could not open {dev}", flush=True)
        return
    out = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    n = 0
    while not stop.is_set():
        ok, frame = cap.read()
        if not ok:
            time.sleep(0.01)  # a stalled camera must not spin a core
            continue
        if frame.shape[1] != W or frame.shape[0] != H:
            frame = cv2.resize(frame, (W, H))
        stamp = time.strftime("%Y-%m-%d %H:%M:%S") + f".{int(time.time() * 10) % 10}"
        cv2.putText(frame, f"{name} {stamp}", (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                    (0, 0, 0), 4, cv2.LINE_AA)
        cv2.putText(frame, f"{name} {stamp}", (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                    (255, 255, 255), 2, cv2.LINE_AA)
        out.write(frame)
        n += 1
        counts[name] = n
    out.release()
    cap.release()


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", required=True, help="path prefix, e.g. videos/eval_1")
    a = p.parse_args()
    os.nice(10)
    prefix = os.path.abspath(os.path.expanduser(a.out))
    os.makedirs(os.path.dirname(prefix), exist_ok=True)
    stop, counts, threads = threading.Event(), {}, []
    for name, dev in CAMS.items():
        path = f"{prefix}_{name}.mp4"
        th = threading.Thread(target=record, args=(name, dev, path, stop, counts))
        th.start()
        threads.append(th)
        print(f"recording {name} -> {path}", flush=True)
    t0 = time.time()
    print("Ctrl+C to stop.", flush=True)
    try:
        while any(th.is_alive() for th in threads):
            time.sleep(5)
            dt = time.time() - t0
            print("  " + "  ".join(f"{k} {v} frames ({v / dt:.1f} fps)"
                                   for k, v in counts.items()), flush=True)
    except KeyboardInterrupt:
        pass
    stop.set()
    for th in threads:
        th.join()
    print(f"stopped after {time.time() - t0:.0f} s: {counts}", flush=True)


if __name__ == "__main__":
    main()
