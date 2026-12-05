#!/usr/bin/env python3
"""場面探しの手がかりを並べる：heatmap の山（よく再生された箇所）と、時刻つきコメント（いいね順）

使い方: python3 bin/hotspots.py sources/<ID>
"""
import json, os, sys

d = sys.argv[1]
info = json.load(open(os.path.join(d, "info.json"), encoding="utf-8"))
print(f"# {info.get('title')}  ({info.get('duration')}秒, 再生 {info.get('view_count'):,})")
hm = info.get("heatmap") or []
if hm:
    peaks = sorted(hm, key=lambda h: -h["value"])[:8]
    print("heatmap 上位:", ", ".join(f"{int(h['start_time'])//60}:{int(h['start_time'])%60:02d}({h['value']:.2f})" for h in sorted(peaks, key=lambda h: h["start_time"])))
cp = os.path.join(d, "comments.json")
if os.path.exists(cp):
    cs = json.load(open(cp, encoding="utf-8"))
    st = [c for c in cs if c["stamps"]][:10]
    for c in st:
        s = c["stamps"][0]
        print(f"  {s//60}:{s%60:02d} 👍{c['likes']:<5} {c['text'][:70].replace(chr(10), ' ')}")
    print("上位コメント:", " / ".join(c["text"][:40].replace("\n", " ") for c in cs[:5]))
