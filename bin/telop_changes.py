#!/usr/bin/env python3
"""元動画の焼き込みテロップ（赤字・緑字・白字）が切り替わる時刻を調べる

使い方: python3 bin/telop_changes.py sources/<ID>/video.mp4 1000 1060
"""
import subprocess, sys
import numpy as np


def changes(src, t0, t1, fps=20, thresh=600):
    w, h = 320, 60
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(t0), "-to", str(t1), "-i", src,
                          "-vf", f"fps={fps},crop=iw:ih/3:0:ih*0.65,scale={w}:{h}", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3).astype(int)
    red = (f[..., 0] > 170) & (f[..., 1] < 80) & (f[..., 2] < 80)
    green = (f[..., 1] > 170) & (f[..., 0] < 140) & (f[..., 2] < 140)   # 電蟹の太客のセリフは緑
    m = red | green | (f.min(axis=3) > 225)
    out = []
    for i in range(1, len(m)):
        d = int((m[i] ^ m[i - 1]).sum())
        if d > thresh:
            out.append((round(t0 + i / fps, 2), d))
    return out


if __name__ == "__main__":
    for t, d in changes(sys.argv[1], float(sys.argv[2]), float(sys.argv[3])):
        print(f"{t:.2f}  change {d}")
