"""Local web UI server for YouTube Shorts Uploader."""

from __future__ import annotations

import json
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

ROOT_DIR = Path(__file__).parent.parent
SRC_DIR = ROOT_DIR / "src"
sys.path.insert(0, str(SRC_DIR))

from dotenv import load_dotenv
load_dotenv(ROOT_DIR / ".env")

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from config import CREDENTIALS_PATH, get_channel_dirs
from models import CommentConfig, UploadConfig

OAUTH_TOKEN_DIR = ROOT_DIR / "OAuth" / "Token"
STATIC_DIR = Path(__file__).parent / "static"

# タイムゾーンなし datetime の fallback は JST として扱う
# YouTube API は RFC 3339 (timezone 必須) を要求するため
JST = timezone(timedelta(hours=9))

app = FastAPI(title="YouTube Shorts Uploader UI")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def index():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/channels")
async def get_channels():
    """OAuth/Token/ 内の .json ファイル stem をチャンネル一覧として返す。"""
    if not OAUTH_TOKEN_DIR.exists():
        return {"channels": []}
    return {"channels": sorted(f.stem for f in OAUTH_TOKEN_DIR.glob("*.json"))}


@app.get("/api/queue/{channel}")
async def get_queue(channel: str):
    """各キューディレクトリのフォルダ数を返す。"""
    dirs = get_channel_dirs(channel)
    return {
        key: len([p for p in path.iterdir() if p.is_dir()]) if path.exists() else 0
        for key, path in dirs.items()
    }


@app.get("/api/details/{channel}")
async def get_details(channel: str):
    """
    全ディレクトリの動画フォルダを走査し、各動画の詳細ステータスを返す。

    各アイテム:
        folder, dir, title, publish_at, status,
        youtube_video_id, comment_posted, error
    """
    dirs = get_channel_dirs(channel)
    items: list[dict] = []

    for dir_key, dir_path in dirs.items():
        if not dir_path.exists():
            continue
        try:
            entries = list(dir_path.iterdir())
        except OSError:
            continue
        for folder in entries:
            if not folder.is_dir():
                continue

            item: dict = {
                "folder": folder.name,
                "dir": dir_key,
                "title": folder.name,
                "publish_at": None,
                "status": "pending",
                "youtube_video_id": None,
                "comment_posted": False,
                "error": None,
            }

            config_file = folder / "upload_config.json"
            if config_file.exists():
                try:
                    with open(config_file, encoding="utf-8") as f:
                        cfg = json.load(f)
                    item["title"] = cfg.get("title", folder.name)
                    item["publish_at"] = cfg.get("publish_at")
                except Exception:
                    pass

            status_file = folder / "status.json"
            if status_file.exists():
                try:
                    with open(status_file, encoding="utf-8") as f:
                        st = json.load(f)
                    item["status"] = st.get("status", "pending")
                    item["youtube_video_id"] = st.get("youtube_video_id")
                    item["comment_posted"] = st.get("comment_posted", False)
                    item["error"] = st.get("error")
                except Exception:
                    pass

            items.append(item)

    # comment_pending → pending → processing → failed → completed の順で表示
    # 同一ステータス内は publish_at 降順（新しい順）
    _pri = {"comment_pending": 0, "pending": 1, "processing": 2, "failed": 3, "completed": 4}
    items.sort(key=lambda x: x.get("publish_at") or "", reverse=True)  # 1st: 日時降順
    items.sort(key=lambda x: _pri.get(x["status"], 5))                 # 2nd: ステータス優先（安定ソート）
    return {"items": items[:50]}


@app.post("/api/register")
async def register(
    channel: str = Form(...),
    title: str = Form(""),
    description: str = Form(""),
    tags: str = Form(""),
    publish_at: str = Form(""),
    comment_enabled: str = Form("true"),
    comment_text: str = Form(""),
    video: UploadFile = File(...),
    config_json: Optional[UploadFile] = File(None),
    run_now: str = Form("false"),
):
    """動画と設定を inbox に保存する。run_now=true なら即時パイプラインを起動する。"""
    run_now_bool = run_now.lower() == "true"
    has_json_file = config_json is not None and bool(config_json.filename)

    if has_json_file:
        try:
            raw = await config_json.read()
            data = json.loads(raw)
            config = UploadConfig.model_validate(data)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"JSONファイルエラー: {e}")
        # GUI で公開日時が指定されていれば JSON の値を上書き
        if publish_at:
            try:
                config = config.model_copy(
                    update={"publish_at": datetime.fromisoformat(publish_at)}
                )
            except Exception as e:
                raise HTTPException(status_code=400, detail=f"公開日時フォーマットエラー: {e}")
    else:
        if not title:
            raise HTTPException(status_code=400, detail="タイトルは必須です")
        if not publish_at:
            raise HTTPException(status_code=400, detail="公開予定日時は必須です")
        tag_list = [t.strip() for t in tags.split(",") if t.strip()]
        try:
            config = UploadConfig(
                channel=channel,
                title=title,
                description=description,
                tags=tag_list,
                publish_at=datetime.fromisoformat(publish_at),
                comment=CommentConfig(
                    enabled=comment_enabled.lower() == "true",
                    text=comment_text,
                ),
            )
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"バリデーションエラー: {e}")

    # タイムゾーンなし = JST として扱う（フォーム入力・JSON両方に適用）
    # YouTube API の publishAt は RFC3339 (timezone 付き) が必須。
    # 未指定のまま送ると UTC として解釈され、+9時間のズレが生じる。
    if config.publish_at.tzinfo is None:
        config = config.model_copy(
            update={"publish_at": config.publish_at.replace(tzinfo=JST)}
        )

    # inbox フォルダを作成
    dirs = get_channel_dirs(channel)
    inbox = dirs["inbox"]
    inbox.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_title = "".join(c for c in config.title[:20] if c.isalnum() or c in "-_")
    folder = inbox / f"{ts}_{safe_title or 'video'}"
    folder.mkdir(parents=True)

    (folder / "video.mp4").write_bytes(await video.read())

    config_data = json.loads(config.model_dump_json())
    (folder / "upload_config.json").write_text(
        json.dumps(config_data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if run_now_bool:
        token_path = str(OAUTH_TOKEN_DIR / f"{channel}.json")
        threading.Thread(
            target=_run_pipeline,
            args=(channel, CREDENTIALS_PATH, token_path),
            daemon=True,
        ).start()

    return {
        "status": "registered",
        "folder": folder.name,
        "channel": channel,
        "run_now": run_now_bool,
    }


@app.post("/api/run/{channel}")
async def trigger_run(channel: str, comment_only: bool = False):
    """
    チャンネルのパイプラインを即時起動する。

    comment_only=true の場合はコメント投稿のみ実行（upload_pipeline はスキップ）。
    """
    token_path = OAUTH_TOKEN_DIR / f"{channel}.json"
    if not token_path.exists():
        raise HTTPException(status_code=404, detail=f"トークンが見つかりません: {token_path}")
    threading.Thread(
        target=_run_pipeline,
        args=(channel, CREDENTIALS_PATH, str(token_path), False, comment_only),
        daemon=True,
    ).start()
    return {"status": "started", "channel": channel, "comment_only": comment_only}


def _run_pipeline(
    channel: str,
    credentials_path: str,
    token_path: str,
    upload_only: bool = False,
    comment_only: bool = False,
) -> None:
    """バックグラウンドスレッドでパイプラインを実行する。"""
    from main import cmd_run
    try:
        cmd_run(
            channel_name=channel,
            credentials_path=credentials_path,
            token_path=token_path,
            upload_only=upload_only,
            comment_only=comment_only,
            # UI から手動実行するときは公開時間ウィンドウを無視して即時投稿する
            force_comment=comment_only,
        )
    except Exception as e:
        print(f"[pipeline error] {channel}: {e}")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
