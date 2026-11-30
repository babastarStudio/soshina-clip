"""Build YouTube API metadata from UploadConfig model."""

from __future__ import annotations

from models import UploadConfig

# システム固定値（AIに毎回書かせない項目）
PRIVACY_STATUS = "private"
CATEGORY_ID = "22"        # People & Blogs
MADE_FOR_KIDS = False
SHORTS_TAG = "#shorts"


def build_upload_params(config: UploadConfig) -> dict:
    """
    UploadConfig モデルから upload_video() 呼び出しに必要なパラメーターを返す。

    - privacy_status は常に "private"（システム固定）
    - description に #shorts が含まれていなければ自動付与

    Returns:
        {
            "title": str,
            "description": str,
            "tags": list[str],
            "publish_at": str | None,
            "privacy_status": str,
        }
    """
    description = config.description
    if SHORTS_TAG not in description:
        description = f"{description}\n\n{SHORTS_TAG}".strip()

    publish_at = config.publish_at.isoformat() if config.publish_at else None

    return {
        "title": config.title,
        "description": description,
        "tags": config.tags,
        "publish_at": publish_at,
        "privacy_status": PRIVACY_STATUS,
    }
