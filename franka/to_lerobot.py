"""Convert raw Franka episodes from `pickplace.py collect` into a LeRobot dataset.

Run in an environment with LeRobot (the Mac .venv or the Spark), not the robot's system Python:
    python franka/to_lerobot.py --raw ~/franka_data/raw --root data/franka_pick_bowl \
        --repo-id local/franka_pick_bowl [--all]

Per frame (30 Hz):
    observation.state = [ee_x, ee_y, ee_z, gripper_width]          (measured)
    action            = [target_x, target_y, target_z, gripper_cmd] (commanded to the
                        impedance controller and gripper at that tick)
    observation.images.<name> = one entry per camera recorded (e.g. top, front)
Orientation is fixed (top-down), so it is not part of state or action. At deployment the
policy's action goes straight back into the same impedance controller and gripper.
By default only episodes with auto_success are kept; pass --all to keep every episode.
"""
import argparse
import json
import os

import numpy as np
from PIL import Image

from lerobot.datasets.lerobot_dataset import LeRobotDataset

NAMES = ["x", "y", "z", "gripper"]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--raw", required=True)
    p.add_argument("--root", required=True)
    p.add_argument("--repo-id", default="local/franka_pick_bowl")
    p.add_argument("--all", action="store_true")
    a = p.parse_args()
    raw = os.path.expanduser(a.raw)

    eps = sorted(d for d in os.listdir(raw) if d.startswith("ep_"))
    fdir = os.path.join(raw, eps[0], "frames")
    cams = sorted(c for c in os.listdir(fdir) if os.path.isdir(os.path.join(fdir, c)))
    sizes = {c: Image.open(os.path.join(fdir, c, "000000.jpg")).size for c in cams}
    meta0 = json.load(open(os.path.join(raw, eps[0], "meta.json")))
    fps = int(meta0.get("fps", 30))

    features = {
        "observation.state": {"dtype": "float32", "shape": (4,), "names": NAMES},
        "action": {"dtype": "float32", "shape": (4,), "names": NAMES},
    }
    for c, (w, h) in sizes.items():
        features[f"observation.images.{c}"] = {"dtype": "video", "shape": (h, w, 3),
                                               "names": ["height", "width", "channels"]}
    ds = LeRobotDataset.create(repo_id=a.repo_id, fps=fps, features=features,
                               root=a.root, robot_type="franka_panda", use_videos=True)
    kept = skipped = 0
    for ep in eps:
        d = os.path.join(raw, ep)
        meta = json.load(open(os.path.join(d, "meta.json")))
        if not (a.all or meta.get("auto_success")):
            skipped += 1
            continue
        z = np.load(os.path.join(d, "data.npz"))
        n = len(z["t"])
        state = np.c_[z["ee"], z["grip_width"]].astype(np.float32)
        action = np.c_[z["target"], z["grip_cmd"]].astype(np.float32)
        for i in range(n):
            frame = {"observation.state": state[i], "action": action[i], "task": meta["task"]}
            for c in cams:
                path = os.path.join(d, "frames", c, f"{i:06d}.jpg")
                frame[f"observation.images.{c}"] = np.asarray(Image.open(path).convert("RGB"))
            ds.add_frame(frame)
        ds.save_episode()
        kept += 1
        print(f"{ep}: {n} frames ({meta.get('position')})", flush=True)
    ds.finalize()
    print(f"Done: {kept} episodes kept, {skipped} skipped -> {a.root}")


if __name__ == "__main__":
    main()
