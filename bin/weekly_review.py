#!/usr/bin/env python3
"""週1回の振り返り：Apps Script が書き出した stats_*.json を投稿ログに反映し、検証中の項目ごとに比べる

使い方:
  python3 bin/weekly_review.py stats_2026-12-10.json [--out docs/weekly/2026-12-10.md]

- logs/posts.csv の各行を、YouTube のタイトル（ヘッダー＋【粗品切り抜き】）か yt_id で stats の動画と結びつけ、
  views / avg_view_pct / subs_gained / likes / comments を書き込む
- 投稿から48時間以上たった動画だけで、layout / header_style / speed / label / variant ごとに中央値を比べる
- 直近の上位コメントを並べる（何が刺さったか・不満は何か）
- サンプルが少ないうちは「傾向」として扱う（3本未満のグループは結論にしない）
"""
import argparse, csv, json, os, statistics
from datetime import datetime, timezone

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
LOG = os.path.join(ROOT, "logs", "posts.csv")
METRICS = ["views", "avg_view_pct", "subs_gained", "likes", "comments"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stats")
    ap.add_argument("--out")
    a = ap.parse_args()
    st = json.load(open(a.stats, encoding="utf-8"))
    now = datetime.now(timezone.utc)

    vids = {v["id"]: v for v in st["videos"]}
    by_title = {v["title"]: v for v in st["videos"]}
    an = {}
    if st.get("analytics") and st["analytics"].get("rows"):
        cols = [h["name"] for h in st["analytics"]["columnHeaders"]]
        for r in st["analytics"]["rows"]:
            an[r[0]] = dict(zip(cols, r))

    rows = list(csv.DictReader(open(LOG, encoding="utf-8")))
    fields = list(rows[0].keys()) if rows else open(LOG, encoding="utf-8").readline().strip().split(",")
    for extra in ["yt_id", "likes", "comments", "checked_at"]:
        if extra not in fields:
            fields.append(extra)
    for r in rows:
        v = vids.get(r.get("yt_id", "")) or by_title.get(f"{r.get('header')}【粗品切り抜き】") or by_title.get(r.get("header", ""))
        if not v:
            continue
        r["yt_id"] = v["id"]
        r["shorts_url"] = r.get("shorts_url") or f"https://youtube.com/shorts/{v['id']}"
        x = an.get(v["id"], {})
        r["views_48h"] = r.get("views_48h") or ""
        age_h = (now - datetime.fromisoformat(v["published_at"].replace("Z", "+00:00"))).total_seconds() / 3600
        if age_h >= 48 and not r["views_48h"]:
            r["views_48h"] = v["views"]          # 48時間を過ぎて最初に見た時の数字（以降は上書きしない）
        r["avg_view_pct"] = x.get("averageViewPercentage", r.get("avg_view_pct", ""))
        r["subs_gained"] = x.get("subscribersGained", r.get("subs_gained", ""))
        r["likes"], r["comments"] = v["likes"], v["comments"]
        r["checked_at"] = st["collected_at"][:10]
    with open(LOG, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})

    def num(x):
        try:
            return float(x)
        except (TypeError, ValueError):
            return None

    done = [r for r in rows if num(r.get("views_48h")) is not None]
    lines = [f"# 振り返り {st['collected_at'][:10]}", "",
             f"- 登録者 {st['channel']['subscribers']} 人 / 総再生 {st['channel']['views']:,} 回 / 動画 {st['channel']['videos']} 本",
             f"- 48時間たった投稿 {len(done)} 本（全 {len(rows)} 本）", ""]
    for key in ["layout", "header_style", "speed", "variant", "label"]:
        groups = {}
        for r in done:
            groups.setdefault(r.get(key) or "-", []).append(r)
        if len(groups) < 2:
            continue
        lines.append(f"## {key} ごと（48時間の再生の中央値 / 平均視聴率の中央値 / 本数）")
        for g, rs in sorted(groups.items(), key=lambda kv: -statistics.median(num(r["views_48h"]) for r in kv[1])):
            vv = statistics.median(num(r["views_48h"]) for r in rs)
            pp = [num(r.get("avg_view_pct")) for r in rs if num(r.get("avg_view_pct")) is not None]
            note = "" if len(rs) >= 3 else "（3本未満：参考）"
            lines.append(f"- {g}: {vv:,.0f} 回 / {statistics.median(pp):.0f}% / {len(rs)} 本{note}" if pp else
                         f"- {g}: {vv:,.0f} 回 / - / {len(rs)} 本{note}")
        lines.append("")
    top = sorted(done, key=lambda r: -num(r["views_48h"]))[:5]
    if top:
        lines.append("## 48時間の再生 上位")
        lines += [f"- {num(r['views_48h']):,.0f} 回  {r.get('header')}（{r.get('label')}・{r.get('duration_sec')}秒）" for r in top]
        lines.append("")
    if st.get("comments"):
        lines.append("## 直近のコメント（いいね順）")
        for vid, cs in st["comments"].items():
            t = vids.get(vid, {}).get("title", vid)
            for c in sorted(cs, key=lambda c: -(c.get("likes") or 0))[:3]:
                lines.append(f"- [{t}] {c['text'][:80]}（👍{c.get('likes', 0)}）")
        lines.append("")
    if st.get("errors"):
        lines += ["## 取得エラー"] + [f"- {e}" for e in st["errors"]] + [""]
    text = "\n".join(lines)
    print(text)
    if a.out:
        os.makedirs(os.path.dirname(a.out), exist_ok=True)
        open(a.out, "w", encoding="utf-8").write(text)


if __name__ == "__main__":
    main()
