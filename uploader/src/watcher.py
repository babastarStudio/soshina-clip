"""
Watchdog-based inbox watcher.

新しいコンテンツフォルダを検知し、status.json を作成する。
メインの処理は upload_pipeline.run() が行う。

Usage:
    python src/watcher.py            # Ctrl+C で停止
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from watchdog.events import DirCreatedEvent, FileSystemEventHandler
from watchdog.observers import Observer

from config import INBOX_DIR, LOGS_DIR
from logger import get_logger
from models import Status

logger = get_logger(__name__, LOGS_DIR)


def _is_content_ready(folder: Path) -> bool:
    return (folder / "script.json").exists() and (folder / "video.mp4").exists()


def _create_initial_status(folder: Path) -> None:
    status_file = folder / "status.json"
    if status_file.exists():
        return
    status = Status(status="pending")
    with open(status_file, "w", encoding="utf-8") as f:
        json.dump(status.model_dump(exclude_none=True), f, ensure_ascii=False, indent=2)
    logger.info(f"status.json 作成: {folder.name}")


class InboxHandler(FileSystemEventHandler):
    """inbox/ 内の変更を監視し、新しいコンテンツを検知する。"""

    def on_created(self, event: DirCreatedEvent) -> None:
        if not event.is_directory:
            path = Path(event.src_path)
            folder = path.parent
            if folder.parent == INBOX_DIR and _is_content_ready(folder):
                _create_initial_status(folder)
                # upload_pipeline を呼ぶ（インポートでよい）
                try:
                    import upload_pipeline
                    api_instance = getattr(upload_pipeline, "_shared_api", None)
                    if api_instance is None:
                        from youtube_api import YouTubeAPI
                        api_instance = YouTubeAPI()
                        upload_pipeline._shared_api = api_instance
                    upload_pipeline.process_pending_folder(folder, api_instance)
                except Exception as e:
                    logger.error(f"アップロードエラー: {e}")


def watch(timeout_sec: int | None = None) -> None:
    """
    inbox/ を監視する。

    Args:
        timeout_sec: 監視時間（秒）。None なら Ctrl+C まで継続。
    """
    INBOX_DIR.mkdir(parents=True, exist_ok=True)
    observer = Observer()
    observer.schedule(InboxHandler(), str(INBOX_DIR), recursive=True)
    observer.start()
    logger.info(f"監視開始: {INBOX_DIR}")

    try:
        if timeout_sec is not None:
            time.sleep(timeout_sec)
        else:
            while True:
                time.sleep(5)
    except KeyboardInterrupt:
        pass
    finally:
        observer.stop()
        observer.join()
        logger.info("監視終了")


if __name__ == "__main__":
    watch()
