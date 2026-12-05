#!/usr/bin/env python3
"""粗品切り抜き Shorts 型A（黒背景）書き出しスクリプト

使い方:
  python3 make_short.py --src clip.mp4 --out out.mp4 \
      --header "日本一のツッコミで殴られた粗品" \
      --source-title "タクシーの運転手に殴られた" \
      [--start 0 --end 12] [--speed 1.1] [--subs subs.json] [--split 9] [--label バチが当たる粗品]

subs.json は元クリップの時刻で [{"s":0.5,"e":2.0,"t":"1-2-4やないかぇー！"}, ...]
"""
import argparse, json, os, subprocess, tempfile
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
VID_Y = 660           # 元動画を置くY座標（16:9 → 1080x608）
HEADER_LIFT = 150     # ラベルが無い時にヘッダーを上げる量
# split レイアウト：テロップの帯（元動画の下 BAND_FROM/720 から下）は横幅そのまま下に置き、上の映像だけ左右を切って大きくする
BAND_FROM = 490       # 既定値。実際は telop_top() で1本ごとに調べる
SPLIT_PIC_Y = 440
TIGHT_VID_Y = 590     # tight レイアウトで動画を置くY座標（見える範囲の真ん中にまとまるよう 2026-12-05 下げた）


def telop_top(src, start, end, step=1.0):
    """切り出す範囲で、焼き込みテロップ（赤・緑・白縁取り）が出る一番上の高さ（720基準）を調べる"""
    import numpy as np
    t, tops = start, []
    while t < end:
        raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", src, "-frames:v", "1",
                              "-vf", "scale=1280:720", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        if len(raw) == 1280 * 720 * 3:
            f = np.frombuffer(raw, np.uint8).reshape(720, 1280, 3).astype(int)[340:]
            m = ((f[..., 0] > 170) & (f[..., 1] < 80) & (f[..., 2] < 80)) | ((f[..., 1] > 170) & (f[..., 0] < 140) & (f[..., 2] < 140))
            rows = np.where(m.sum(axis=1) > 25)[0]
            if len(rows):
                tops.append(340 + int(rows.min()))
        t += step
    if not tops:
        return BAND_FROM
    tops.sort()
    return max(360, min(560, tops[max(0, len(tops) // 50)] - 14))   # ほぼ最小（外れ値を少し除く）から少し上
FONT_DIRS = ["/usr/share/fonts/opentype/noto", "/System/Library/Fonts", "C:/Windows/Fonts"]

def load_config():
    cfg = {}
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config.env")
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                cfg[k] = v.strip().strip('"')
    return cfg


CFG = load_config()
YELLOW = CFG.get("ACCENT_COLOR", "#ffd400")


def font(weight, size):
    names = {"black": ["NotoSansCJK-Black.ttc", "ヒラギノ角ゴシック W9.ttc", "YuGothB.ttc"],
             "bold": ["NotoSansCJK-Bold.ttc", "ヒラギノ角ゴシック W6.ttc", "YuGothB.ttc"],
             "medium": ["NotoSansCJK-Medium.ttc", "ヒラギノ角ゴシック W4.ttc", "YuGothM.ttc"]}[weight]
    names = names + ["NotoSansCJK-Bold.ttc", "NotoSansCJK-Regular.ttc"]  # 太さが無い環境での代替
    for d in FONT_DIRS:
        for n in names:
            p = os.path.join(d, n)
            if os.path.exists(p):
                return ImageFont.truetype(p, size, index=0)
    raise SystemExit("日本語フォントが見つかりません")


def ctext(d, y, t, f, fill, stroke=0):
    w = d.textlength(t, font=f)
    d.text(((W - w) / 2, y), t, font=f, fill=fill, stroke_width=stroke, stroke_fill="black")


def split_header(text, split=None):
    """2行に分割。split 指定がなければ「〜な粗品」部分が2行目に来るよう後ろから区切る"""
    if split is not None:
        return text[:split], text[split:]
    if len(text) <= 10:
        return "", text
    for tail in ("な粗品", "る粗品", "た粗品", "粗品"):
        if text.endswith(tail):
            break
    cut = max(len(text) - 10, len(text) // 2)
    for p in ("で", "が", "に", "を", "は", "と", "も"):  # 助詞の直後で切る
        i = text.rfind(p, 0, len(text) - 3)
        if i >= 0 and len(text) - (i + 1) <= 10 and i + 1 <= 11:
            cut = i + 1
            break
    return text[:cut], text[cut:]


def overlay_png(path, header, source_title, split, label, context="", vid_bottom=1268, cta="", header_box=False, tight=False, theme="dark"):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", CFG.get("LABEL_ICON", ""))
    has_icon = bool(CFG.get("LABEL_ICON")) and os.path.isfile(icon_path)
    icon_pos = CFG.get("ICON_POS", "cta")      # cta: 登録の呼びかけの左 / source: 元動画タイトルの左 / label: ラベルの右（旧）
    if label:                                   # ラベル（黄色ピル）は 2026-12-05 で廃止。--label を渡した時だけ描く
        ft = font("bold", 34)
        tw = d.textlength(label, font=ft)
        x0 = (W - tw) / 2
        d.rounded_rectangle([x0 - 24, 250, x0 + tw + 24, 310], radius=30, fill=YELLOW)
        d.text((x0, 254), label, font=ft, fill="black")
    l1, l2 = split_header(header, split)
    fh = font("black", 96 if tight else 84)
    dy = 0 if label else -HEADER_LIFT   # ラベルが無い時はヘッダーを上に詰める
    if tight:
        dy += 100   # tight では動画を下げた分ヘッダーも下げる
    if header_box:
        top = (350 if l1 else 405) + dy
        d.rounded_rectangle([40, top, W - 40, 575 + dy], radius=28, fill=(0, 0, 0, 215))
    for line in (l1, l2):
        if d.textlength(line, font=fh) > 1000:
            raise SystemExit(f"ヘッダーの1行が長すぎます: {line}（10文字目安）")
    c1, c2, sw = ("white", YELLOW, 6) if theme == "dark" else ("#111111", "#e60012", 0)
    if l1:
        ctext(d, 360 + dy, l1, fh, c1, sw)
    ctext(d, (470 if l1 else 415) + dy, l2, fh, c2, sw)
    if context:   # 状況の一言（動画の直下）。長い時は2行まで
        fc = font("bold", 46)
        lines = [context[i:i + 20] for i in range(0, len(context), 20)][:2]
        for i, ln in enumerate(lines):
            ctext(d, vid_bottom + 36 + i * 62, ln, fc, "white", 4)
    if cta:   # 登録の呼びかけ。「＼ … ／」の形なら顔アイコンを ＼ の内側に入れる（2026-12-05）
        fcta = font("black", 50)
        y = (vid_bottom + 120) if tight else 1470   # 通常は YouTube の表示（下から約2割）に重ならない一番下
        txt = cta.replace("|", "")
        isz = 76 if (has_icon and icon_pos == "cta") else 0
        if txt.startswith("＼") and txt.endswith("／"):
            left, body, right = "＼ ", txt[1:-1].strip() + " ", "／"
        else:
            left, body, right = "", txt + " ", ""
        parts = [left, body, right]
        ws = [d.textlength(t, font=fcta) for t in parts]
        gap = 10 if isz else 0
        total = sum(ws) + (isz + gap if isz else 0)
        x = (W - total) / 2
        col, sk = (YELLOW, 5) if theme == "dark" else ("#e60012", 0)
        d.text((x, y), left, font=fcta, fill=col, stroke_width=sk, stroke_fill="black"); x += ws[0]
        if isz:    # 顔アイコン（花の粗品）
            ic = Image.open(icon_path).convert("RGBA"); ic.thumbnail((isz, isz), Image.LANCZOS)
            im.alpha_composite(ic, (int(x), int(y + 34 - ic.height / 2))); x += isz + gap
        d.text((x, y), body, font=fcta, fill=col, stroke_width=sk, stroke_fill="black"); x += ws[1]
        d.text((x, y), right, font=fcta, fill=col, stroke_width=sk, stroke_fill="black")
    if source_title:
        sy = (vid_bottom + 190) if context else (vid_bottom + 40)
        st_text, fs = f"「{source_title}」より", font("medium", 32)
        if has_icon and icon_pos == "source":
            sw = d.textlength(st_text, font=fs); isz = 48
            ic = Image.open(icon_path).convert("RGBA"); ic.thumbnail((isz, isz), Image.LANCZOS)
            sx = (W - sw - isz - 10) / 2
            im.alpha_composite(ic, (int(sx), int(sy + 22 - ic.height / 2)))
            d.text((sx + isz + 10, sy), st_text, font=fs, fill="#bdbdbd" if theme == "dark" else "#333333")
        else:
            ctext(d, sy, st_text, fs, "#bdbdbd" if theme == "dark" else "#333333")
    im.save(path)


def overlay_wide_png(path, header, source_title, label):
    WW, HH = 1920, 1080
    im = Image.new("RGBA", (WW, HH), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    ft, fh = font("bold", 34), font("black", 64)
    tw = d.textlength(label, font=ft)
    hw = d.textlength(header, font=fh)
    icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", CFG.get("LABEL_ICON", ""))
    has_icon = bool(CFG.get("LABEL_ICON")) and os.path.isfile(icon_path)
    isz = 70 if has_icon else 0
    total = tw + 48 + 24 + hw + (isz + 16 if has_icon else 0)
    x = (WW - total) / 2
    d.rounded_rectangle([x, 44, x + tw + 48, 104], radius=30, fill=YELLOW)
    d.text((x + 24, 48), label, font=ft, fill="black")
    x += tw + 48 + 24
    l1, l2 = split_header(header)
    d.text((x, 30), l1, font=fh, fill="white", stroke_width=5, stroke_fill="black")
    d.text((x + d.textlength(l1, font=fh), 30), l2, font=fh, fill=YELLOW, stroke_width=5, stroke_fill="black")
    if has_icon:
        ic = Image.open(icon_path).convert("RGBA"); ic.thumbnail((isz, isz), Image.LANCZOS)
        im.alpha_composite(ic, (int(x + hw + 16), int(74 - ic.height / 2)))
    if source_title:
        f2 = font("medium", 30); t = f"「{source_title}」より"
        d.text(((WW - d.textlength(t, font=f2)) / 2, 1030), t, font=f2, fill="#bdbdbd")
    im.save(path)


def sub_png(path, text):
    im = Image.new("RGBA", (W, 160), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f = font("black", 70)
    while d.textlength(text, font=f) > 860 and f.size > 44:   # 右側のボタン領域を避ける
        f = font("black", f.size - 4)
    w = d.textlength(text, font=f)
    d.text(((W - w) / 2, 20), text, font=f, fill="white", stroke_width=7, stroke_fill="black")
    im.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--header", required=True); ap.add_argument("--source-title", default="")
    ap.add_argument("--start", type=float, default=0); ap.add_argument("--end", type=float)
    ap.add_argument("--speed", type=float, default=float(CFG.get("DEFAULT_SPEED", 1.0))); ap.add_argument("--subs")
    ap.add_argument("--split", type=int)
    ap.add_argument("--label", default="", help="（廃止）黄色ピルのラベル。空なら描かない")
    ap.add_argument("--context", default="", help="動画の下に出す状況の一言（20字×2行まで）")
    ap.add_argument("--zoom", type=float, default=1.0, help="動画の拡大率。左右を切って大きく見せる（例 1.25）")
    ap.add_argument("--cta", default=CFG.get("CTA_TEXT", ""), help="登録の呼びかけ。「|」より前が黄色。空文字で消す")
    ap.add_argument("--segments", help="複数区間をつなぐ: 976.2-994.15,1010.95-1036.9,...（--start/--end の代わり）")
    ap.add_argument("--wide", action="store_true", help="横長(1920x1080)で書き出す。1分以上3分未満の動画用")
    ap.add_argument("--max-mb", type=float, default=float(CFG.get("UPLOAD_MAX_MB", 9.5)),
                    help="これを超えたら2パスで収める（クラウド→ドライブのアップロード上限10MBのため）")
    ap.add_argument("--bg", choices=["black", "blur"], default=CFG.get("BG_STYLE", "black"), help="背景：黒／動画をぼかしたもの")
    ap.add_argument("--header-box", action="store_true", default=CFG.get("HEADER_BOX", "") == "1", help="ヘッダーの後ろに黒い帯")
    ap.add_argument("--layout", choices=["letterbox", "split", "tight"], default=CFG.get("LAYOUT", "letterbox"),
                    help="letterbox: 横長をそのまま / split: 映像を大きく、テロップの帯は下に横幅そのまま")
    ap.add_argument("--pic-crop", type=int, default=int(CFG.get("SPLIT_PIC_CROP", 820)),
                    help="split の時、上の映像を横何px（元動画1280基準）で切り出すか。小さいほど大きく映る")
    ap.add_argument("--theme", choices=["dark", "yellow"], default=CFG.get("THEME", "dark"), help="dark: 黒背景 / yellow: 黄色背景＋黒赤の見出し")
    ap.add_argument("--blur-bright", type=float, default=float(CFG.get("BLUR_BRIGHT", -0.32)), help="ぼかし背景の明るさ（0に近いほど明るい）")
    ap.add_argument("--still", type=float, help="この秒（切り出し後）の1枚だけPNGで書き出す（見本用）")
    a = ap.parse_args()

    tmp = tempfile.mkdtemp()
    vh = round(608 * a.zoom / 2) * 2
    vid_y = VID_Y - 40 if a.zoom > 1 else VID_Y   # 拡大分は主に下へ伸ばす（ヘッダーと重ねない）
    if a.layout == "tight" and not a.wide:   # ヘッダーのすぐ下に動画、その下に文字を寄せる（余白を減らす）
        vid_y = TIGHT_VID_Y
    if a.layout == "split" and not a.wide:
        cw = a.pic_crop
        band_from = telop_top(a.src, a.start, a.end if a.end else a.start + 60) if not a.segments else BAND_FROM
        band_from -= band_from % 2
        pic_h = round(band_from * 1080 / cw / 2) * 2
        band_h = round((720 - band_from) * 1080 / 1280 / 2) * 2
        print(f"split: テロップ帯は {band_from}/720 から下、映像 1080x{pic_h} + 帯 1080x{band_h}")
        vid_y, vh = SPLIT_PIC_Y, pic_h + band_h      # 下の文字の位置計算用（映像＋帯の下端）
    ov = os.path.join(tmp, "ov.png")
    if a.wide:
        overlay_wide_png(ov, a.header, a.source_title, a.label)
    else:
        overlay_png(ov, a.header, a.source_title, a.split, a.label, a.context, vid_y + vh, a.cta, a.header_box,
                    tight=(a.layout == "tight"), theme=a.theme)
    subs = json.load(open(a.subs, encoding="utf-8")) if a.subs else []

    sp = a.speed
    scale = (f"scale=-2:{vh},crop=1080:{vh}" if a.zoom > 1 else "scale=1080:-2")
    if a.segments:
        segs = [tuple(map(float, x.split("-"))) for x in a.segments.split(",")]
        base = min(x for x, _ in segs)
        a.start = base
        inputs = ["-ss", str(base), "-to", str(max(y for _, y in segs)), "-i", a.src, "-i", ov]
        fc = []
        for i, (x, y) in enumerate(segs):
            fc.append(f"[0:v]trim=start={x - base:.3f}:end={y - base:.3f},setpts=PTS-STARTPTS[sv{i}]")
            fc.append(f"[0:a]atrim=start={x - base:.3f}:end={y - base:.3f},asetpts=PTS-STARTPTS[sa{i}]")
        fc.append("".join(f"[sv{i}][sa{i}]" for i in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=1[cv][ca]")
        vin, ain = "[cv]", "[ca]"
    else:
        inputs = ["-ss", str(a.start)] + (["-to", str(a.end)] if a.end else []) + ["-i", a.src, "-i", ov]
        fc, vin, ain = [], "[0:v]", "[0:a]"
    if a.wide:   # 動画は 1600x900 で中央（上下にヘッダーと元タイトルの帯）
        scale, pad = "scale=1600:900", "pad=1920:1080:160:116:black"
    else:
        pad = f"pad=1080:1920:0:{vid_y}:{'0xFFD400' if a.theme == 'yellow' else 'black'}"
    if a.layout == "split" and not a.wide:
        base = "[bgb]" if a.bg == "blur" else "[blk]"
        fc += [f"{vin}setpts=PTS/{sp},scale=1280:720,setsar=1,split=3[s1][s2][s3]",
               f"[s1]crop={cw}:{band_from}:{(1280 - cw) // 2}:0,scale=1080:{pic_h}[pic]",
               f"[s2]crop=1280:{720 - band_from}:0:{band_from},scale=1080:{band_h}[band]",
               ("[s3]scale=-2:1920,crop=1080:1920,boxblur=30:3,eq=brightness=-0.32:saturation=0.8[bgb]" if a.bg == "blur"
                else "[s3]scale=1080:1920,drawbox=c=black:t=fill[blk]"),
               f"{base}[pic]overlay=0:{vid_y}[t1]",
               f"[t1][band]overlay=0:{vid_y + pic_h},setsar=1[bg]",
               "[bg][1:v]overlay=0:0[v0]"]
    elif a.bg == "blur" and not a.wide:   # 背景に同じ動画を拡大・ぼかし・暗くして敷く
        fc += [f"{vin}setpts=PTS/{sp},split[fgsrc][bgsrc]",
               # 背景にはテロップの無い上半分だけを使う（下を使うとテロップが大きくぼけて映る）
               f"[bgsrc]crop=iw:ih*0.5:0:0,scale=-2:1920,crop=1080:1920,boxblur=30:3,eq=brightness={a.blur_bright}:saturation=0.9[bgb]",
               f"[fgsrc]{scale}[fg]",
               f"[bgb][fg]overlay=0:{vid_y},setsar=1[bg]",
               "[bg][1:v]overlay=0:0[v0]"]
    else:
        fc += [f"{vin}setpts=PTS/{sp},{scale},{pad},setsar=1[bg]",
               "[bg][1:v]overlay=0:0[v0]"]
    last = "v0"
    for i, s in enumerate(subs):
        p = os.path.join(tmp, f"s{i}.png"); sub_png(p, s["t"])
        inputs += ["-i", p]
        st, en = (s["s"] - a.start) / sp, (s["e"] - a.start) / sp
        fc.append(f"[{last}][{i + 2}:v]overlay=0:1280:enable='between(t,{st:.3f},{en:.3f})'[v{i + 1}]")
        last = f"v{i + 1}"
    fc.append(f"{ain}atempo={sp}[a]")
    if a.still is not None:
        cmd = ["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(fc[:-1]),
               "-map", f"[{last}]", "-ss", str(a.still), "-frames:v", "1", a.out]
        subprocess.run(cmd, check=True); print("done:", a.out); return
    cmd = ["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(fc),
           "-map", f"[{last}]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", CFG.get("VIDEO_CRF", "20"),
           "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", a.out]
    subprocess.run(cmd, check=True)
    fit_size(a.out, a.max_mb, tmp)
    print("done:", a.out)


def fit_size(path, max_mb, tmp):
    """ファイルが max_mb を超えたら、映像のビットレートを決めて2パスで収め直す"""
    if not max_mb or os.path.getsize(path) <= max_mb * 1e6:
        return
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                               capture_output=True, text=True, check=True).stdout)
    vb = int(((max_mb - 0.2) * 1e6 * 8 / dur - 128e3) / 1000)
    small, log = os.path.join(tmp, "small.mp4"), os.path.join(tmp, "pass")
    base = ["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-c:v", "libx264", "-preset", "slow",
            "-b:v", f"{vb}k", "-passlogfile", log]
    subprocess.run(base + ["-pass", "1", "-an", "-f", "null", os.devnull], check=True)
    subprocess.run(base + ["-pass", "2", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                           "-movflags", "+faststart", small], check=True)
    os.replace(small, path)
    print(f"size: {os.path.getsize(path) / 1e6:.1f} MB（{max_mb} MB 以下に収めた）")


if __name__ == "__main__":
    main()
