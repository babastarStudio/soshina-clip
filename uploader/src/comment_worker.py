"""
Comment worker: post comment after video goes public.

OS スケジューラー（Windowsタスクスケジューラー）から5分ごとに呼び出す。
ループなし・デーモンなし。
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from config import (
    CREDENTIALS_PATH,
    TOKEN_PATH,
    COMMENT_WINDOW_BEFORE_MIN,
    COMMENT_WINDOW_AFTER_MIN,
    COMMENT_RETRY_INTERVALS,
    get_channel_dirs,
)
from logger import get_logger
from models import Status
from validator import load_and_validate_config
from youtube_api import YouTubeAPI

logger = get_logger(__name__)


def _read_status(folder: Path) -> Status | None:
    status_file = folder / "status.json"
    if not status_file.exists():
        return None
    with open(status_file, encoding="utf-8") as f:
        return Status.model_validate(json.load(f))


def _write_status(folder: Path, status: Status) -> None:
    with open(folder / "status.json", "w", encoding="utf-8") as f:
        json.dump(status.model_dump(exclude_none=True), f, ensure_ascii=False, indent=2)


def _is_within_window(publish_at_str: str) -> bool:
    """
    現在時刻が publish_at の前後ウィンドウ内かどうかを確認する。

    ウィンドウ外ならAPIコールをスキップする（API節約）。
    """
    publish_at = datetime.fromisoformat(publish_at_str)
    if publish_at.tzinfo is None:
        publish_at = publish_at.replace(tzinfo=timezone.utc)

    now = datetime.now(timezone.utc)
    window_start = publish_at - timedelta(minutes=COMMENT_WINDOW_BEFORE_MIN)
    window_end = publish_at + timedelta(minutes=COMMENT_WINDOW_AFTER_MIN)

    return window_start <= now <= window_end


def _try_post_comment(
    api: YouTubeAPI,
    video_id: str,
    comment_text: str,
) -> bool:
    """
    動画が public になっていればコメントを投稿する。

    Returns:
        成功なら True、公開前なら False、全リトライ失敗なら False
    """
    for i, wait_sec in enumerate(COMMENT_RETRY_INTERVALS):
        try:
            privacy = api.get_video_status(video_id)
            logger.info(f"  動画ステータス確認: {privacy} ({video_id})")

            if privacy == "public":
                logger.info(f"  コメント投稿: {comment_text[:30]}...")
                api.post_comment(video_id, comment_text)
                logger.info("  コメント投稿完了")
                return True
            else:
                logger.info(f"  まだ非公開。次の試行まで待機 ({i+1}/{len(COMMENT_RETRY_INTERVALS)})")
                if i < len(COMMENT_RETRY_INTERVALS) - 1:
                    time.sleep(wait_sec)

        except Exception as e:
            logger.warning(f"  コメント投稿エラー ({i+1}/{len(COMMENT_RETRY_INTERVALS)}): {e}")
            if i < len(COMMENT_RETRY_INTERVALS) - 1:
                time.sleep(wait_sec)

    return False


def process_comment_pending_folder(
    folder: Path,
    api: YouTubeAPI,
    force: bool = False,
) -> None:
    """
    1件の comment_pending フォルダを処理する。

    force=True のとき公開時間ウィンドウチェックをスキップする。
    UIから手動実行する場合など、時間帯に関わらず即時投稿したいときに使う。
    """
    status = _read_status(folder)
    if not status or status.status != "comment_pending":
        return

    if status.comment_posted:
        # 重複防止: すでに投稿済みならステータスを修正
        status.status = "completed"
        status.completed_at = datetime.now(timezone.utc).isoformat()
        _write_status(folder, status)
        return

    video_id = status.youtube_video_id
    publish_at = status.publish_at

    if not video_id:
        logger.warning(f"{folder.name}: youtube_video_id が未設定。スキップ")
        return

    # 公開時間ウィンドウ外ならAPIコールしない
    # force=True（UI手動実行）のときはこのチェックをスキップする
    if not force and publish_at and not _is_within_window(publish_at):
        logger.info(f"{folder.name}: 公開ウィンドウ外。スキップ (publish_at: {publish_at})")
        return

    # upload_config.json からコメント文を取得
    config_path = folder / "upload_config.json"
    try:
        config = load_and_validate_config(config_path)
        comment_text = config.comment.text
    except Exception as e:
        logger.error(f"{folder.name}: upload_config.json 読み込み失敗: {e}")
        return

    logger.info(f"コメント投稿処理: {folder.name} ({video_id})")
    success = _try_post_comment(api, video_id, comment_text)

    if success:
        status.comment_posted = True
        status.status = "completed"
        status.completed_at = datetime.now(timezone.utc).isoformat()
        _write_status(folder, status)
        logger.info(f"完了: {folder.name}")
    else:
        # 全リトライ失敗 → status は comment_pending のまま（次回ワーカーで再試行）
        logger.warning(f"{folder.name}: コメント投稿失敗。次回の実行で再試行します")


def run(
    channel_name: str,
    credentials_path: str = CREDENTIALS_PATH,
    token_path: str = TOKEN_PATH,
    force: bool = False,
) -> None:
    """
    completed/ 内の comment_pending フォルダをすべて処理する。

    OS スケジューラーから定期的に呼び出す。
    force=True のときは公開時間ウィンドウを無視して全件処理する（UI手動実行用）。
    """
    dirs = get_channel_dirs(channel_name)
    completed_dir = dirs["completed"]

    if not completed_dir.exists():
        logger.info(f"completed/ が存在しません: {completed_dir}")
        return

    pending = [
        f for f in completed_dir.iterdir()
        if f.is_dir() and (s := _read_status(f)) and s.status == "comment_pending"
    ]

    if not pending:
        logger.info(f"comment_pending ({channel_name}): 処理対象なし")
        return

    logger.info(f"comment_pending ({channel_name}): {len(pending)}件を処理します (force={force})")
    api = YouTubeAPI(credentials_path=credentials_path, token_path=token_path)

    for folder in pending:
        process_comment_pending_folder(folder, api, force=force)
