#!/usr/bin/env python3
"""予約する前の自動チェック。1つでも NG があれば予約しない（stage_post の前に必ず通す）

使い方:
  python3 bin/check_post.py --video out/<ID>_<n>.mp4 --src sources/<ID>/video.mp4 \
      --start 1187.65 --end 1250.55 --header "日本一のツッコミで殴られた粗品" --label バチが当たる粗品 \
      [--config out/stage/<投稿ID>/upload_config.json] [--video-id <元動画ID>]

見ること:
  動画   … 60秒未満 / 9.5MB以下 / 1080x1920 / 音声あり
  切り方 … 始まりと終わりがテロップの切り替わりに合っている／言葉の途中で切れていない（bin/boundary.py）
  文字   … ヘッダー1行10文字×2行以内 / ラベルが決まった3つのどれか
  投稿   … タイトル末尾【粗品切り抜き】/ 出典コメントにURL / 公開まで3時間以上 / 60秒未満
  並び   … 直前の投稿と同じ元動画ではない / 直近10本のラベル割合（参考表示）
"""
import argparse, csv, json, os, subprocess, sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_short import load_config, split_header  # noqa: E402
from telop_changes import changes  # noqa: E402

CFG = load_config()
LABELS = CFG.get("LABELS", "").split(",")
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
results = []


def ok(cond, name, detail=""):
    results.append(("OK " if cond else "NG ", name, detail))
    return cond


def warn(name, detail):
    results.append(("注意", name, detail))


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height",
                        "-of", "json", path], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--src")
    ap.add_argument("--start", type=float)
    ap.add_argument("--end", type=float)
    ap.add_argument("--header", required=True)
    ap.add_argument("--split", type=int)
    ap.add_argument("--label", default="", help="（廃止）旧3分類。渡した時だけ確認する")
    ap.add_argument("--config")
    ap.add_argument("--video-id")
    a = ap.parse_args()

    # 動画
    p = probe(a.video)
    dur = float(p["format"]["duration"])
    v = next((s for s in p["streams"] if s["codec_type"] == "video"), {})
    ok(dur < 59.5, "長さ 60秒未満", f"{dur:.1f}秒")
    size = os.path.getsize(a.video) / 1e6
    ok(size <= float(CFG.get("UPLOAD_MAX_MB", 9.5)), "大きさ 9.5MB以下", f"{size:.1f}MB")
    ok((v.get("width"), v.get("height")) == (1080, 1920), "画面 1080x1920", f"{v.get('width')}x{v.get('height')}")
    ok(any(s["codec_type"] == "audio" for s in p["streams"]), "音声あり")

    # 切り方（テロップの切り替わりに合っているか）
    if a.src and a.start is not None and a.end is not None:
        # 始まり：前のテロップの切れ端が映らないよう、切り替わりの直後（0.2秒以内）から
        ch = [c for c, _ in changes(a.src, max(0, a.start - 1.5), a.start + 1.5)]
        near = min((abs(c - a.start) for c in ch), default=99)
        ok(near <= 0.2, "始まりがテロップの切り替わり", f"{a.start:.2f}秒（最寄りの切り替わりまで {near:.2f}秒）")
        # 終わり：言い切った直後ならテロップの途中でよい。最後の0.4秒に新しいテロップが一瞬映らないこと
        ch = [c for c, _ in changes(a.src, a.end - 0.6, a.end + 0.05)]
        flash = [c for c in ch if a.end - 0.4 < c < a.end - 0.05]
        ok(not flash, "終わりに次のテロップが一瞬映らない", f"{a.end:.2f}秒" + (f"（{flash[0]:.2f}秒に切り替わり）" if flash else ""))

    # 言葉の途中で切れていないか（始まり・終わりの前後を単語単位で書き起こす）
    if a.src and a.start is not None and a.end is not None:
        from boundary import check as bcheck
        for t, name in ((a.start, "始まり"), (a.end, "終わり")):
            good, msg = bcheck(a.src, t, name)
            ok(good, f"{name}が言葉の切れ目", msg.split("：", 1)[-1])

    # 文字
    l1, l2 = split_header(a.header, a.split)
    ok(len(l1) <= 10 and len(l2) <= 10, "ヘッダー 1行10文字×2行", f"「{l1}」「{l2}」")
    if a.label:
        ok(a.label in LABELS, "ラベル", a.label)

    # 投稿設定
    if a.config:
        c = json.load(open(a.config, encoding="utf-8"))
        ok(c["title"].endswith("【粗品切り抜き】"), "タイトル末尾【粗品切り抜き】", c["title"])
        ok(c["title"].startswith(a.header), "タイトル＝ヘッダー", "")
        ok("youtu" in c.get("comment", {}).get("text", ""), "出典コメントにURL")
        lead = (datetime.fromisoformat(c["publish_at"]) - datetime.now(timezone.utc)).total_seconds() / 3600
        ok(lead >= 3, "公開まで3時間以上", f"{lead:.1f}時間後")

    # 並び（posts.csv）
    log = os.path.join(ROOT, CFG.get("POST_LOG", "logs/posts.csv"))
    rows = list(csv.DictReader(open(log, encoding="utf-8"))) if os.path.exists(log) else []
    if a.video_id and rows:
        ok(rows[-1].get("video_id") != a.video_id, "直前の投稿と別の元動画", rows[-1].get("video_id", ""))
    recent = [r.get("label") for r in rows[-10:] if r.get("label")]
    if recent and a.label:
        warn("直近のラベル割合（目安 6:3:1）", " / ".join(f"{l}:{recent.count(l)}" for l in LABELS))

    for st, name, detail in results:
        print(f"[{st}] {name}  {detail}")
    bad = [r for r in results if r[0] == "NG "]
    print("→ 予約してOK" if not bad else f"→ NG が {len(bad)} 件。直してから予約する")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
