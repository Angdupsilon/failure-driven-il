"""Encode videos for a dataset whose batch encoding crashed (frames left as PNGs in images/).

lerobot-rollout --dataset.video_encoding_batch_size=N crashes at the end of a fresh dataset
(meta.episodes is still None while recording). This replays the per-episode video save the way
it runs during recording, then writes the video columns into the episodes parquet.
Usage: python tools/encode_pending_videos.py data/<dataset>
"""
import sys
from pathlib import Path

import pandas as pd

from lerobot.datasets.dataset_metadata import LeRobotDatasetMetadata
from lerobot.datasets.dataset_writer import DatasetWriter

root = Path(sys.argv[1])
meta = LeRobotDatasetMetadata(f"local/{root.name}", root=root)
n = meta.total_episodes
assert len(meta.episodes) == n and all(c == 0 for c in meta.episodes["data/chunk_index"])
ep_path = root / "meta/episodes/chunk-000/file-000.parquet"
df = pd.read_parquet(ep_path)
assert len(df) == n

writer = DatasetWriter(meta, root, None, None, None, batch_encoding_size=n)
meta.episodes = None  # as during recording
for key in meta.video_keys:
    meta.latest_episode = None
    for ep in range(n):
        md = writer._save_episode_video(key, ep)
        md.pop("episode_index")
        for col, v in md.items():
            df.loc[df["episode_index"] == ep, col] = v
        meta.latest_episode = {k: [v] for k, v in md.items()}
        print(f"{key} ep {ep}: {md[f'videos/{key}/from_timestamp']:.2f}-{md[f'videos/{key}/to_timestamp']:.2f}s", flush=True)

for key in meta.video_keys:
    for s in ("chunk_index", "file_index"):
        df[f"videos/{key}/{s}"] = df[f"videos/{key}/{s}"].astype("int64")
    for s in ("from_timestamp", "to_timestamp"):
        df[f"videos/{key}/{s}"] = df[f"videos/{key}/{s}"].astype("float64")
df.to_parquet(ep_path)
print("done")
