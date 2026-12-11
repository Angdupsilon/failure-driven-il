"""Write a copy of a LeRobot dataset with the idle time at the start and end of each episode cut off.

"Idle" means the leader arm (the action) isn't moving. Each episode keeps a short lead-in
before the first motion and a short tail at rest after the last motion, so the policy
still learns to start promptly and to stop at rest.

    python tools/trim_dataset.py SRC_ROOT DST_ROOT DST_REPO_ID [--exclude 17 21 30] [--limit N]

The source dataset is never modified.
"""

import argparse
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

from lerobot.datasets.lerobot_dataset import LeRobotDataset
from lerobot.utils.constants import DEFAULT_FEATURES

MOTION_THRESH = 0.5  # summed |Δaction| per frame (degrees) that counts as "moving"
LEAD_S = 0.3  # kept before the first motion
TAIL_S = 1.0  # kept at rest after the last motion


def decode(video: Path, start_s: float, n: int, w: int, h: int) -> np.ndarray:
    """Decode n RGB frames starting at start_s with ffmpeg (frame-accurate seek)."""
    out = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-ss", f"{start_s:.6f}", "-i", str(video),
         "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True, check=True,
    ).stdout
    frames = np.frombuffer(out, np.uint8).reshape(-1, h, w, 3)
    if len(frames) != n:
        raise RuntimeError(f"{video}: wanted {n} frames from {start_s:.2f}s, got {len(frames)}")
    return frames


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src_root", type=Path)
    ap.add_argument("dst_root", type=Path)
    ap.add_argument("dst_repo_id")
    ap.add_argument("--exclude", type=int, nargs="*", default=[])
    ap.add_argument("--limit", type=int, default=None, help="only the first N kept episodes (testing)")
    ap.add_argument("--cut-start", nargs="*", default=[], metavar="EP=SECONDS",
                    help="drop the first SECONDS of episode EP before trimming (e.g. arm still settling into rest)")
    args = ap.parse_args()

    if args.dst_root.exists():
        raise SystemExit(f"{args.dst_root} already exists; remove it or pick another path")

    src = LeRobotDataset("src", root=args.src_root)
    fps = src.meta.fps
    features = {k: v for k, v in src.meta.features.items() if k not in DEFAULT_FEATURES}
    video_keys = list(src.meta.video_keys)
    data = pd.concat(pd.read_parquet(f) for f in sorted((args.src_root / "data").glob("*/*.parquet")))
    episodes = pd.concat(
        pd.read_parquet(f) for f in sorted((args.src_root / "meta" / "episodes").glob("*/*.parquet"))
    )
    tasks = src.meta.tasks  # index: task string, column task_index
    task_by_index = {int(i): t for t, i in zip(tasks.index, tasks["task_index"])}
    cut_start = {int(k): float(v) for k, v in (c.split("=") for c in args.cut_start)}

    dst = LeRobotDataset.create(
        repo_id=args.dst_repo_id, fps=fps, features=features, root=args.dst_root,
        robot_type=src.meta.robot_type, use_videos=True,
    )

    kept = 0
    report = []
    for _, ep in episodes.sort_values("episode_index").iterrows():
        i = int(ep["episode_index"])
        if i in args.exclude:
            continue
        if args.limit is not None and kept >= args.limit:
            break
        g = data[data["episode_index"] == i].sort_values("frame_index")
        action = np.stack(g["action"].to_numpy()).astype(np.float32)
        state = np.stack(g["observation.state"].to_numpy()).astype(np.float32)
        skip = round(cut_start.get(i, 0.0) * fps)
        moving = np.where(np.abs(np.diff(action, axis=0)).sum(1) > MOTION_THRESH)[0]
        moving = moving[moving >= skip]
        first, last = int(moving[0]), int(moving[-1]) + 1
        s = max(skip, first - round(LEAD_S * fps))
        e = min(len(g), last + round(TAIL_S * fps))
        n = e - s

        frames = {}
        for key in video_keys:
            h, w = features[key]["shape"][:2]
            video = args.src_root / src.meta.video_path.format(
                video_key=key,
                chunk_index=int(ep[f"videos/{key}/chunk_index"]),
                file_index=int(ep[f"videos/{key}/file_index"]),
            )
            start = float(ep[f"videos/{key}/from_timestamp"]) + s / fps
            frames[key] = decode(video, start, n, w, h)

        task = task_by_index[int(g["task_index"].iloc[0])]
        for k in range(n):
            frame = {"action": action[s + k], "observation.state": state[s + k], "task": task}
            for key in video_keys:
                frame[key] = frames[key][k]
            dst.add_frame(frame)
        dst.save_episode()
        report.append((i, len(g) / fps, n / fps))
        kept += 1
        print(f"ep {i:2d}: {len(g) / fps:5.1f}s -> {n / fps:5.1f}s  (new index {kept - 1})", flush=True)

    dst.finalize()
    before = sum(r[1] for r in report)
    after = sum(r[2] for r in report)
    print(f"{kept} episodes, {before / 60:.1f} min -> {after / 60:.1f} min of data; written to {args.dst_root}")


if __name__ == "__main__":
    main()
