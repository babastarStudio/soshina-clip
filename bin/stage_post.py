#!/usr/bin/env python3
"""完成動画を、Apps Script の予約投稿用に分割して out/stage/<投稿ID>/ に用意する

使い方:
  python3 bin/stage_post.py out/<ID>_1.mp4 --post-id 20261203_1 \
      --title "日本一のツッコミで殴られた粗品" --publish-at 2026-12-03T19:00:00+09:00 \
      --source-title "タクシーの運転手に殴られた" --channel "粗品 Official Channel" \
      --source-url "https://youtu.be/oE5ZWpCevSg?t=976"

できるもの:
  video.mp4.part000 ...  最後以外は 256KiB の倍数（YouTube の分割アップロードの決まり）で、
                         クラウド→ドライブの1回の送信上限（約3.1MB）に収まる 2.75MiB ずつ
  upload_config.json     最後にドライブへ置く（Apps Script はこれを「置き終わり」の合図にする）

ドライブへは Claude がコネクタで inbox/<投稿ID>/ に部品→upload_config.json の順に置く。
"""
import argparse, hashlib, json, os, sys
from datetime import datetime

CHUNK = 11 * 256 * 1024          # 2,883,584 バイト
HASHTAGS = ["#粗品", "#霜降り明星", "#粗品切り抜き", "#shorts"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--post-id", required=True, help="例 20261203_1（ドライブのフォルダ名になる）")
    ap.add_argument("--title", required=True)
    ap.add_argument("--publish-at", required=True, help="例 2026-12-03T19:00:00+09:00")
    ap.add_argument("--source-title", required=True)
    ap.add_argument("--channel", default="粗品 Official Channel")
    ap.add_argument("--source-url", required=True)
    ap.add_argument("--no-comment", action="store_true")
    ap.add_argument("--people", default="", help="登場人物（カンマ区切り）。ハッシュタグとタグに足す 例: 太客,シモタ")
    ap.add_argument("--no-suffix", action="store_true", help="YouTubeタイトル末尾の【粗品切り抜き】を付けない（比較用）")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "out", "stage"))
    a = ap.parse_args()

    people = [x.strip().lstrip("#") for x in a.people.split(",") if x.strip()]
    yt_title = a.title if a.no_suffix else f"{a.title}【粗品切り抜き】"
    if len(yt_title) > 100:
        sys.exit("タイトルが100文字を超えています")
    t = datetime.fromisoformat(a.publish_at)
    if t.tzinfo is None:
        sys.exit("publish-at にはタイムゾーン（+09:00）を付けてください")

    d = os.path.join(a.out, a.post_id)
    os.makedirs(d, exist_ok=True)
    data = open(a.video, "rb").read()
    parts = []
    for i in range(0, len(data), CHUNK):
        name = f"video.mp4.part{i // CHUNK:03d}"
        chunk = data[i:i + CHUNK]
        open(os.path.join(d, name), "wb").write(chunk)
        parts.append({"name": name, "sha256": hashlib.sha256(chunk).hexdigest()})

    cfg = {
        "title": yt_title,
        "description": f"{a.title}\n\n「{a.source_title}」より\n\n" + " ".join(HASHTAGS + [f"#{p}" for p in people]),
        "tags": ["粗品", "霜降り明星", "粗品切り抜き", "切り抜き"] + people,
        "publish_at": a.publish_at,
        "comment": {"enabled": not a.no_comment,
                    "text": f"出典：{a.channel}「{a.source_title}」\n{a.source_url}"},
        "video": {"parts": parts, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()},
    }
    json.dump(cfg, open(os.path.join(d, "upload_config.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print(d)
    for p in parts:
        n = os.path.join(d, p["name"])
        print(f"  {p['name']}  {os.path.getsize(n):>9}  sha256:{hashlib.sha256(open(n, 'rb').read()).hexdigest()}")
    print(f"  upload_config.json  sha256:{hashlib.sha256(open(os.path.join(d, 'upload_config.json'), 'rb').read()).hexdigest()}")


if __name__ == "__main__":
    main()
