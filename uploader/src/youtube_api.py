"""
YouTube Data API v3 wrapper.

独立してインポート可能なモジュール。
他プロジェクト（mitimiti等）からも直接インポートして使用できる。

Usage:
    from youtube_api import YouTubeAPI

    api = YouTubeAPI(
        credentials_path="credentials/youtube_oauth.json",
        token_path="credentials/token.json",
    )
    video_id = api.upload_video(
        video_path="video.mp4",
        title="タイトル",
        description="説明文",
        tags=["タグ"],
        publish_at="2026-05-10T21:00:00+09:00",
        privacy_status="private",
    )
"""

from __future__ import annotations

import os
import time
from pathlib import Path

try:
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    from googleapiclient.errors import HttpError
except ImportError as e:
    raise ImportError(
        "Google APIライブラリが必要です:\n"
        "pip install google-api-python-client google-auth-oauthlib google-auth-httplib2"
    ) from e

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]

_DEFAULT_CRED_PATHS = [
    Path.home() / ".config" / "yt-uploader" / "oauth.json",
    Path("credentials") / "youtube_oauth.json",
]


def _resolve_credentials(credentials_path: str | None) -> str:
    if credentials_path and os.path.exists(credentials_path):
        return credentials_path

    env = os.environ.get("YT_CREDENTIALS_PATH")
    if env and os.path.exists(env):
        return env

    for p in _DEFAULT_CRED_PATHS:
        if p.exists():
            return str(p)

    paths_str = "\n".join(f"  - {p}" for p in _DEFAULT_CRED_PATHS)
    raise FileNotFoundError(
        "YouTube OAuth2 認証情報ファイルが見つかりません。\n"
        f"以下のいずれかに配置してください:\n{paths_str}\n"
        "または環境変数 YT_CREDENTIALS_PATH で指定してください。"
    )


def _resolve_token(token_path: str | None, credentials_path: str) -> str:
    if token_path:
        return token_path
    env = os.environ.get("YT_TOKEN_PATH")
    if env:
        return env
    cred_dir = os.path.dirname(os.path.abspath(credentials_path))
    return os.path.join(cred_dir, "token.json")


class YouTubeAPI:
    """YouTube Data API v3 の薄いラッパー。認証は初回のみ実施。"""

    def __init__(
        self,
        credentials_path: str | None = None,
        token_path: str | None = None,
    ) -> None:
        self._cred_file = _resolve_credentials(credentials_path)
        self._tok_file = _resolve_token(token_path, self._cred_file)
        self._service = self._build_service()

    # ── 認証 ──────────────────────────────────────────────────

    def _build_service(self):
        creds = self._authenticate()
        return build("youtube", "v3", credentials=creds)

    def _authenticate(self) -> Credentials:
        creds = None
        if os.path.exists(self._tok_file):
            creds = Credentials.from_authorized_user_file(self._tok_file, SCOPES)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                print("トークンをリフレッシュ中...")
                creds.refresh(Request())
            else:
                print("ブラウザで認証を行ってください...")
                flow = InstalledAppFlow.from_client_secrets_file(
                    self._cred_file, SCOPES
                )
                creds = flow.run_local_server(port=0)

            tok_dir = os.path.dirname(self._tok_file)
            if tok_dir:
                os.makedirs(tok_dir, exist_ok=True)
            with open(self._tok_file, "w", encoding="utf-8") as f:
                f.write(creds.to_json())
            print(f"トークン保存: {self._tok_file}")

        return creds

    # ── アップロード ───────────────────────────────────────────

    def upload_video(
        self,
        video_path: str,
        title: str,
        description: str,
        tags: list[str],
        publish_at: str | None = None,
        privacy_status: str = "public",
        category_id: str = "27",
        language: str = "ja",
        max_retries: int = 3,
        chunk_size_mb: int = 8,
    ) -> str:
        """
        動画をアップロードし、動画 ID を返す。

        Args:
            video_path: 動画ファイルパス
            title: タイトル（100文字以内）
            description: 説明文（#shorts が含まれていなければ自動付加）
            tags: タグリスト
            publish_at: 予約投稿日時（ISO8601）。None なら即時公開
            privacy_status: public / private / unlisted
            category_id: YouTube カテゴリーID（デフォルト: 27=教育）
            language: 動画の言語（デフォルト: ja）
            max_retries: 最大リトライ回数
            chunk_size_mb: チャンクサイズ（MB）

        Returns:
            YouTube 動画 ID
        """
        if "#shorts" not in description and "#Shorts" not in description:
            description = description + "\n#shorts" if description else "#shorts"

        actual_privacy = "private" if publish_at else privacy_status
        body: dict = {
            "snippet": {
                "title": title,
                "description": description,
                "tags": tags,
                "categoryId": category_id,
                "defaultLanguage": language,
            },
            "status": {
                "privacyStatus": actual_privacy,
                "selfDeclaredMadeForKids": False,
            },
        }
        if publish_at:
            body["status"]["publishAt"] = publish_at

        media = MediaFileUpload(
            video_path,
            mimetype="video/mp4",
            resumable=True,
            chunksize=chunk_size_mb * 1024 * 1024,
        )

        return self._upload_with_retry(body, media, max_retries)

    def _upload_with_retry(
        self, body: dict, media: MediaFileUpload, max_retries: int
    ) -> str:
        for attempt in range(1, max_retries + 1):
            try:
                print(f"  アップロード中... ({attempt}/{max_retries})")
                request = self._service.videos().insert(
                    part="snippet,status",
                    body=body,
                    media_body=media,
                )
                response = None
                while response is None:
                    status, response = request.next_chunk()
                    if status:
                        print(f"  進捗: {int(status.progress() * 100)}%")
                return response["id"]

            except HttpError as e:
                print(f"  HTTPエラー ({attempt}/{max_retries}): {e}")
                if attempt < max_retries:
                    self._backoff(attempt)
                else:
                    raise RuntimeError(f"アップロード失敗（{max_retries}回）: {e}") from e
            except Exception as e:
                print(f"  エラー ({attempt}/{max_retries}): {e}")
                if attempt < max_retries:
                    self._backoff(attempt)
                else:
                    raise RuntimeError(f"アップロード失敗（{max_retries}回）: {e}") from e

        raise RuntimeError("到達不能コード")

    # ── 動画ステータス確認 ─────────────────────────────────────

    def get_video_status(self, video_id: str) -> str:
        """
        動画の privacyStatus を返す。

        Returns:
            "public" / "private" / "unlisted"
        """
        response = (
            self._service.videos()
            .list(part="status", id=video_id)
            .execute()
        )
        items = response.get("items", [])
        if not items:
            raise ValueError(f"動画が見つかりません: {video_id}")
        return items[0]["status"]["privacyStatus"]

    # ── コメント投稿 ───────────────────────────────────────────

    def post_comment(self, video_id: str, text: str) -> None:
        """動画にトップレベルコメントを投稿する。"""
        self._service.commentThreads().insert(
            part="snippet",
            body={
                "snippet": {
                    "videoId": video_id,
                    "topLevelComment": {
                        "snippet": {"textOriginal": text}
                    },
                }
            },
        ).execute()

    # ── ユーティリティ ─────────────────────────────────────────

    @staticmethod
    def _backoff(attempt: int) -> None:
        wait = 2 ** attempt
        print(f"  {wait}秒後にリトライ...")
        time.sleep(wait)
