"""Stitch JPEG frames from render_video.mjs into an MP4 (OpenCV, no ffmpeg needed).

    python frames_to_mp4.py <framesDir> <out.mp4> [fps=30]
"""
import glob
import sys

import cv2

frames_dir, out = sys.argv[1], sys.argv[2]
fps = float(sys.argv[3]) if len(sys.argv) > 3 else 30.0
files = sorted(glob.glob(f"{frames_dir}/f*.jpg"))
if not files:
    sys.exit("no frames found")
h, w = cv2.imread(files[0]).shape[:2]
vw = cv2.VideoWriter(out, cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
if not vw.isOpened():
    sys.exit("could not open the video writer")
for f in files:
    vw.write(cv2.imread(f))
vw.release()
print(f"wrote {out}: {len(files)} frames, {len(files) / fps:.1f} s, {w}x{h}")
