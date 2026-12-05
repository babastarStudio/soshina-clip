#!/usr/bin/env python3
"""切れ目の確認：始まり・終わりの前後を単語単位で書き起こし、言葉の途中で切れていないかを見る

使い方:
  python3 bin/boundary.py sources/<ID>/video.mp4 --start 471.2 --end 556.6
  python3 bin/boundary.py sources/<ID>/video.mp4 --end 556.6 --suggest   # 安全な終わりの候補も出す

- 切れ目をまたいで発話している単語があれば NG
- --suggest：終わりの後ろ12秒を見て、「発話が0.35秒以上途切れる所」かつ「テロップの切り替わり」に近い候補を出す
  （オチの後の笑い・拍手の切れ目を選ぶ。言い切ってから終わるため）
"""
import argparse, os, subprocess, sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from telop_changes import changes  # noqa: E402

_model = None


def words(src, t0, t1):
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        _model = WhisperModel("small", device="cpu", compute_type="int8")
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(max(0, t0)), "-to", str(t1), "-i", src,
                          "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    segs, _ = _model.transcribe(a, language="ja", word_timestamps=True)
    out = []
    for s in segs:
        for w in s.words:
            out.append((t0 + w.start, t0 + w.end, w.word))
    return out


def crossing(ws, t, margin=0.08):
    return [w for w in ws if w[0] + margin < t < w[1] - margin]


def check(src, t, label):
    ws = words(src, t - 6, t + 4)
    cross = crossing(ws, t)
    before = "".join(w[2] for w in ws if w[1] <= t)[-25:]
    after = "".join(w[2] for w in ws if w[0] >= t)[:25]
    return not cross, f"{label} {t:.2f}秒：…{before} ｜ {after}…" + (f"  ← 「{cross[0][2]}」の途中" if cross else "")


def suggest(src, end, span=12):
    ws = words(src, end - 2, end + span)
    gaps = []
    for (a0, a1, _), (b0, _, _) in zip(ws, ws[1:]):
        if b0 - a1 >= 0.35 and a1 >= end - 0.5:
            gaps.append((a1, b0))
    if ws and ws[-1][1] < end + span - 0.5:
        gaps.append((ws[-1][1], end + span))
    tc = [c for c, _ in changes(src, end - 1, end + span + 1)]
    out = []
    for g0, g1 in gaps:
        inside = [c for c in tc if g0 - 0.05 <= c <= g1 + 0.05]
        cut = inside[0] if inside else round(g0 + 0.25, 2)
        said = "".join(w[2] for w in ws if w[1] <= g0 + 0.01)[-30:]
        out.append((cut, bool(inside), said))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--start", type=float)
    ap.add_argument("--end", type=float)
    ap.add_argument("--suggest", action="store_true")
    a = ap.parse_args()
    bad = False
    for t, lab in ((a.start, "始まり"), (a.end, "終わり")):
        if t is not None:
            good, msg = check(a.src, t, lab)
            print(("[OK ] " if good else "[NG ] ") + msg)
            bad |= not good
    if a.suggest and a.end is not None:
        print("終わりの候補（発話の切れ目。◎=テロップの切り替わりと一致）:")
        for cut, tele, said in suggest(a.src, a.end):
            print(f"  {cut:.2f}秒 {'◎' if tele else '・'} …{said}")
    sys.exit(1 if bad else 0)
