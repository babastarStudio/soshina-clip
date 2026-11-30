"""Upload pipeline: pending → comment_pending (or completed)."""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from config import CREDENTIALS_PATH, TOKEN_PATH, get_channel_dirs
from logger import get_logger
from metadata_builder import build_upload_params
from models import Status
from validator import load_and_validate_config, validate_video, ValidationError_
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


def _move_folder(src: Path, dst_dir: Path) -> Path:
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / src.name
    shutil.move(str(src), str(dst))
    return dst


def _is_ready(folder: Path) -> bool:
    """upload_config.json と video.mp4 の両方が存在するか確認する。"""
    return (folder / "upload_config.json").exists() and (folder / "video.mp4").exists()


def process_pending_folder(
    folder: Path,
    api: YouTubeAPI,
    dirs: dict[str, Path],
) -> bool:
    """
    1件のコンテンツフォルダをアップロードパイプラインで処理する。

    Args:
        folder: inbox 内の対象フォルダ
        api: YouTubeAPI インスタンス
        dirs: get_channel_dirs() で取得したディレクトリ辞書

    Returns:
        成功なら True
    """
    logger.info(f"処理開始: {folder.name}")

    # processing/ に移動
    proc_folder = _move_folder(folder, dirs["processing"])
    _write_status(proc_folder, Status(status="processing"))

    try:
        # バリデーション
        config = load_and_validate_config(proc_folder / "upload_config.json")
        validate_video(proc_folder / "video.mp4")

        # アップロード
        params = build_upload_params(config)
        logger.info(f"アップロード開始: {params['title']}")

        video_id = api.upload_video(
            video_path=str(proc_folder / "video.mp4"),
            **params,
        )
        logger.info(f"アップロード完了: https://youtu.be/{video_id}")

        # ステータス更新: comment_pending または completed
        comment_cfg = config.comment
        if comment_cfg.enabled and comment_cfg.text:
            new_status = Status(
                status="comment_pending",
                youtube_video_id=video_id,
                publish_at=params["publish_at"],
                comment_posted=False,
            )
        else:
            new_status = Status(
                status="completed",
                youtube_video_id=video_id,
                publish_at=params["publish_at"],
                comment_posted=False,
                completed_at=datetime.now(timezone.utc).isoformat(),
            )

        # completed/ に移動
        done_folder = _move_folder(proc_folder, dirs["completed"])
        _write_status(done_folder, new_status)
        logger.info(f"完了 → completed/{folder.name} [{new_status.status}]")
        return True

    except (FileNotFoundError, ValidationError_) as e:
        logger.error(f"バリデーションエラー: {e}")
        _write_status(proc_folder, Status(status="failed", error=str(e)))
        _move_folder(proc_folder, dirs["failed"])
        return False

    except Exception as e:
        logger.error(f"アップロードエラー: {e}")
        _write_status(proc_folder, Status(status="failed", error=str(e)))
        _move_folder(proc_folder, dirs["failed"])
        return False


def run(
    channel_name: str,
    credentials_path: str = CREDENTIALS_PATH,
    token_path: str = TOKEN_PATH,
) -> None:
    """
    inbox/ 内の全 pending フォルダを処理する。

    OS スケジューラーから定期的に呼び出す。
    """
    dirs = get_channel_dirs(channel_name)
    inbox_dir = dirs["inbox"]

    if not inbox_dir.exists():
        logger.info(f"inbox が存在しません: {inbox_dir}")
        return

    pending_folders = [
        f for f in inbox_dir.iterdir()
        if f.is_dir() and _is_ready(f)
        and (_read_status(f) is None or _read_status(f).status == "pending")
    ]

    if not pending_folders:
        logger.info(f"inbox ({channel_name}): 処理対象なし")
        return

    logger.info(f"inbox ({channel_name}): {len(pending_folders)}件を処理します")
    api = YouTubeAPI(credentials_path=credentials_path, token_path=token_path)

    for folder in pending_folders:
        process_pending_folder(folder, api, dirs)
