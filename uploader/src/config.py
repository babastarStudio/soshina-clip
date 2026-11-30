"""Configuration: paths and settings."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# youtube-shorts-uploader/ root
BASE_DIR = Path(__file__).parent.parent

# Gドライブのアップローダーベースパス（チャンネル別ディレクトリの親）
GDRIVE_UPLOADER_BASE = Path(
    os.getenv("GDRIVE_UPLOADER_BASE", r"G:\マイドライブ\youtube\uploader")
)

# スクリプト制作資産の保存先（アップロードシステムは読まない）
SCRIPTS_DIR = BASE_DIR / "scripts"

CREDENTIALS_DIR = BASE_DIR / "credentials"
LOGS_DIR = BASE_DIR / "logs"

CREDENTIALS_PATH: str = os.getenv(
    "YT_CREDENTIALS_PATH",
    str(CREDENTIALS_DIR / "youtube_oauth.json"),
)
TOKEN_PATH: str = os.getenv(
    "YT_TOKEN_PATH",
    str(CREDENTIALS_DIR / "token.json"),
)

# Comment worker: API check window around publish_at
COMMENT_WINDOW_BEFORE_MIN: int = 10
COMMENT_WINDOW_AFTER_MIN: int = 15

# Comment retry (exponential: 30, 60, 120, 240, 300 sec)
COMMENT_RETRY_INTERVALS: list[int] = [30, 60, 120, 240, 300]


def get_channel_dirs(channel_name: str) -> dict[str, Path]:
    """
    チャンネル名（トークンファイルのstem）からGドライブ上の各ディレクトリを返す。

    例: channel_name="mitimiti" →
        {
            "inbox":      G:/マイドライブ/youtube/uploader/mitimiti/inbox,
            "processing": G:/マイドライブ/youtube/uploader/mitimiti/processing,
            "completed":  G:/マイドライブ/youtube/uploader/mitimiti/completed,
            "failed":     G:/マイドライブ/youtube/uploader/mitimiti/failed,
        }
    """
    base = GDRIVE_UPLOADER_BASE / channel_name
    return {
        "inbox":      base / "inbox",
        "processing": base / "processing",
        "completed":  base / "completed",
        "failed":     base / "failed",
    }
