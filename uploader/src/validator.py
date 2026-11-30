"""Validation for upload_config.json and video file."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from models import UploadConfig


class ValidationError_(Exception):
    pass


def load_and_validate_config(config_path: Path) -> UploadConfig:
    """
    upload_config.json を読み込んでバリデーションし、UploadConfig モデルを返す。

    Raises:
        ValidationError_: バリデーション失敗時
        FileNotFoundError: ファイルが存在しない時
    """
    if not config_path.exists():
        raise FileNotFoundError(f"upload_config.json が見つかりません: {config_path}")

    with open(config_path, encoding="utf-8") as f:
        data = json.load(f)

    try:
        return UploadConfig.model_validate(data)
    except ValidationError as e:
        raise ValidationError_(f"upload_config.json のバリデーションエラー: {e}") from e


def validate_video(video_path: Path) -> None:
    """
    動画ファイルの存在を確認する。

    Raises:
        FileNotFoundError: ファイルが存在しない時
        ValidationError_: ファイルが空の時
    """
    if not video_path.exists():
        raise FileNotFoundError(f"動画ファイルが見つかりません: {video_path}")
    if video_path.stat().st_size == 0:
        raise ValidationError_(f"動画ファイルが空です: {video_path}")
