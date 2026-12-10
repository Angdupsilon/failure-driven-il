"""Compare the live top camera with the reference frame from the recorded demos.

Run from your own terminal (it needs macOS camera permission):
    python tools/check_camera.py            # live camera, index 1
    python tools/check_camera.py 0          # another camera index
    python tools/check_camera.py some.png   # check a saved image instead

It matches features (wood grain, table edge, marker board) between the live frame
and tools/reference_top.png, fits a similarity transform, and prints the shift,
zoom and rotation. It also writes tools/overlay.png (live | reference | 50/50
blend; ghosting = misalignment). Nudge the camera and re-run until it says OK.
"""

import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).parent
REF_PATH = HERE / "reference_top.png"

# What counts as "aligned": the scene must land within a few pixels of where it was.
MAX_SHIFT_PX = 3.0
MAX_SCALE_ERR = 0.01  # 1 % zoom
MAX_ROT_DEG = 0.5


def grab(source: str) -> np.ndarray:
    if not source.isdigit():
        img = cv2.imread(source)
        if img is None:
            sys.exit(f"Could not read image {source}")
        return img
    cap = cv2.VideoCapture(int(source))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    ok, img = False, None
    for _ in range(15):  # let auto-exposure settle
        ok, img = cap.read()
    cap.release()
    if not ok:
        sys.exit(f"Could not read camera {source} (camera permission? wrong index?)")
    return img


def estimate(ref: np.ndarray, live: np.ndarray):
    """Return (dx, dy, scale, rot_deg, inliers, corner_err_px) or None if no fit."""
    orb = cv2.ORB_create(4000)
    g = lambda im: cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    k1, d1 = orb.detectAndCompute(g(ref), None)
    k2, d2 = orb.detectAndCompute(g(live), None)
    if d1 is None or d2 is None:
        return None
    matches = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(d1, d2, k=2)
    good = [m for m, n in (p for p in matches if len(p) == 2) if m.distance < 0.75 * n.distance]
    if len(good) < 12:
        return None
    src = np.float32([k1[m.queryIdx].pt for m in good])
    dst = np.float32([k2[m.trainIdx].pt for m in good])
    M, inl = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=3.0)
    if M is None or inl.sum() < 12:
        return None
    scale = float(np.hypot(M[0, 0], M[1, 0]))
    rot = float(np.degrees(np.arctan2(M[1, 0], M[0, 0])))
    h, w = ref.shape[:2]
    corners = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    moved = corners @ M[:, :2].T + M[:, 2]
    corner_err = float(np.max(np.linalg.norm(moved - corners, axis=1)))
    return float(M[0, 2]), float(M[1, 2]), scale, rot, int(inl.sum()), corner_err


def main() -> None:
    source = sys.argv[1] if len(sys.argv) > 1 else "1"
    ref = cv2.imread(str(REF_PATH))
    live = cv2.resize(grab(source), (ref.shape[1], ref.shape[0]))
    cv2.imwrite(str(HERE / "overlay.png"), np.hstack([live, ref, cv2.addWeighted(ref, 0.5, live, 0.5, 0)]))

    est = estimate(ref, live)
    if est is None:
        print("Could not match the scene to the reference -> MOVE CAMERA (way off, or view blocked)")
    else:
        dx, dy, scale, rot, inliers, corner_err = est
        ok = corner_err < MAX_SHIFT_PX and abs(scale - 1) < MAX_SCALE_ERR and abs(rot) < MAX_ROT_DEG
        print(f"worst corner moved {corner_err:.1f}px | zoom {100 * (scale - 1):+.1f}% | "
              f"rotation {rot:+.2f} deg | ({inliers} matched points)")
        if ok:
            print("-> OK: aligned")
        else:
            hints = []
            if abs(scale - 1) >= MAX_SCALE_ERR:
                hints.append("scene looks bigger: move camera back / higher" if scale > 1
                             else "scene looks smaller: move camera closer / lower")
            if abs(rot) >= MAX_ROT_DEG:
                hints.append(f"roll the camera {'clockwise' if rot > 0 else 'counter-clockwise'}")
            if abs(dx) >= MAX_SHIFT_PX:
                # Panning the camera right moves the scene left in the image, so follow the scene.
                hints.append(f"scene is {abs(dx):.0f}px too far {'right' if dx > 0 else 'left'}: "
                             f"pan camera {'right' if dx > 0 else 'left'}")
            if abs(dy) >= MAX_SHIFT_PX:
                hints.append(f"scene is {abs(dy):.0f}px too far {'down' if dy > 0 else 'up'}: "
                             f"tilt camera {'down' if dy > 0 else 'up'}")
            print("-> MOVE CAMERA: " + "; ".join(hints or ["small combined offset, compare the overlay"]))
    print(f"overlay: {HERE / 'overlay.png'}")


if __name__ == "__main__":
    main()
