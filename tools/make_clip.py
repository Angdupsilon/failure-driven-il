"""Cut one episode from a LeRobot dataset into a side-by-side (top | wrist) MP4 with a caption.
Usage: python tools/make_clip.py data/<dataset> <episode> "<caption>" out.mp4 [speed]
"""
import glob
import subprocess
import sys

import pandas as pd

root, ep, caption, out = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
speed = float(sys.argv[5]) if len(sys.argv) > 5 else 1.0
eps = pd.concat(pd.read_parquet(f) for f in glob.glob(f"{root}/meta/episodes/*/*.parquet"))
r = eps[eps.episode_index == ep].iloc[0]
inputs = []
for cam in ("top", "wrist"):
    k = f"videos/observation.images.{cam}"
    t0, t1 = float(r[f"{k}/from_timestamp"]), float(r[f"{k}/to_timestamp"])
    path = f"{root}/videos/observation.images.{cam}/chunk-{int(r[f'{k}/chunk_index']):03d}/file-{int(r[f'{k}/file_index']):03d}.mp4"
    inputs += ["-ss", f"{t0:.3f}", "-t", f"{t1 - t0:.3f}", "-i", path]
# Caption rendered with PIL (this ffmpeg build has no drawtext filter).
from PIL import Image, ImageDraw, ImageFont
font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 30)
box = ImageDraw.Draw(Image.new("RGBA", (1, 1))).textbbox((0, 0), caption, font=font)
img = Image.new("RGBA", (box[2] + 28, box[3] + 22), (0, 0, 0, 160))
ImageDraw.Draw(img).text((14, 8), caption, font=font, fill="white")
cap_png = out.rsplit(".", 1)[0] + "_caption.png"
img.save(cap_png)
vf = f"[0:v]scale=640:480[a];[1:v]scale=640:480[b];[a][b]hstack,setpts=PTS/{speed}[s];[s][2:v]overlay=16:16[v]"
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-i", cap_png, "-filter_complex", vf, "-map", "[v]",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "23", out], check=True)
import os
os.remove(cap_png)
print("wrote", out)
