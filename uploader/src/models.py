"""Pydantic models for upload_config.json and status.json."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, field_validator


class CommentConfig(BaseModel):
    enabled: bool = True
    text: str = ""


class UploadConfig(BaseModel):
    """
    upload_config.json のモデル。

    YouTubeへの投稿設定のみを持つ。
    動画制作資産（theme/hook/body）は scripts/ で別管理。
    """

    channel: str
    title: str
    description: str = ""
    tags: list[str] = []
    publish_at: datetime
    comment: CommentConfig = CommentConfig()

    # privacy_status はシステム側で "private" に固定
    # （AIに毎回書かせると値がブレるため）

    @field_validator("title")
    @classmethod
    def title_length(cls, v: str) -> str:
        if len(v) > 100:
            raise ValueError(f"タイトルは100文字以内にしてください (現在: {len(v)}文字)")
        return v

    @field_validator("description")
    @classmethod
    def description_length(cls, v: str) -> str:
        if len(v) > 5000:
            raise ValueError(f"説明文は5000文字以内にしてください (現在: {len(v)}文字)")
        return v


class Status(BaseModel):
    status: str
    youtube_video_id: Optional[str] = None
    publish_at: Optional[str] = None
    comment_posted: bool = False
    completed_at: Optional[str] = None
    error: Optional[str] = None
