"""Cut Franka eval segments (front | wrist side by side) into one captioned MP4.

Usage: python tools/make_franka_clip.py [--front-crop W:H:X:Y] <video prefix> <video start HH:MM:SS.s> <speed> out.mp4 \
           "HH:MM:SS-HH:MM:SS=caption" ["HH:MM:SS-HH:MM:SS=caption" ...]
<video prefix> is e.g. data/franka_scripted_eval/results/scripted_eval_2 (reads _front.mp4 and
_top.mp4). Times are the wall-clock stamps burned into the frames (same clock as runs.log); the
video start is the stamp on frame 0. --front-crop keeps only that box of the front camera
(e.g. the table and arm, without the room); the wrist view is scaled to the same height.
"""
import os
import subprocess
import sys
import tempfile
from datetime import datetime

from PIL import Image, ImageDraw, ImageFont

args = sys.argv[1:]
crop = None
if args[0] == "--front-crop":
    crop, args = args[1], args[2:]
prefix, start, speed, out = args[0], args[1], float(args[2]), args[3]
segs = args[4:]
if crop:
    cw, ch = (int(v) for v in crop.split(":")[:2])
    front_vf = f"crop={crop},scale=640:{round(640 * ch / cw / 2) * 2}"
    height = round(640 * ch / cw / 2) * 2
else:
    front_vf, height = "scale=640:480", 480


def secs(hms):
    t = datetime.strptime(hms, "%H:%M:%S.%f" if "." in hms else "%H:%M:%S")
    return t.hour * 3600 + t.minute * 60 + t.second + t.microsecond / 1e6


def caption_png(text, path):
    font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 28)
    box = ImageDraw.Draw(Image.new("RGBA", (1, 1))).textbbox((0, 0), text, font=font)
    img = Image.new("RGBA", (box[2] + 28, box[3] + 22), (0, 0, 0, 170))
    ImageDraw.Draw(img).text((14, 8), text, font=font, fill="white")
    img.save(path)


t0 = secs(start)
tmp = tempfile.mkdtemp()
parts = []
for i, seg in enumerate(segs):
    span, text = seg.split("=", 1)
    a, b = (secs(x) - t0 for x in span.split("-"))
    cap = os.path.join(tmp, f"cap{i}.png")
    caption_png(text, cap)
    part = os.path.join(tmp, f"part{i}.mp4")
    # Caption sits at the bottom so it never covers the burned-in camera timestamps.
    vf = (f"[0:v]{front_vf}[a];[1:v]scale=-2:{height}[b];[a][b]hstack,setpts=PTS/{speed}[s];"
          f"[s][2:v]overlay=16:H-h-16[v]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error",
                    "-ss", f"{a:.2f}", "-t", f"{b - a:.2f}", "-i", f"{prefix}_front.mp4",
                    "-ss", f"{a:.2f}", "-t", f"{b - a:.2f}", "-i", f"{prefix}_top.mp4",
                    "-i", cap, "-filter_complex", vf, "-map", "[v]", "-r", "30",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "23", part], check=True)
    parts.append(part)
lst = os.path.join(tmp, "list.txt")
with open(lst, "w") as f:
    f.writelines(f"file '{p}'\n" for p in parts)
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst,
                "-c", "copy", "-movflags", "+faststart", out], check=True)
print("wrote", out)
