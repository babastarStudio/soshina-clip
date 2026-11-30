"""
Entry point: upload pipeline + comment worker.

Windowsタスクスケジューラーから定期的に実行する。
ループなし・デーモンなし。1回実行して終了。

Usage:
    python src/main.py --token OAuth/Token/mitimiti.json
    python src/main.py --token OAuth/Token/buzz.json --upload-only
    python src/main.py --token OAuth/Token/taboo.json --comment-only
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# src/ を Python パスに追加
sys.path.insert(0, str(Path(__file__).parent))

from config import CREDENTIALS_PATH, TOKEN_PATH, LOGS_DIR
from logger import get_logger

logger = get_logger("main", LOGS_DIR)


def cmd_run(
    channel_name: str,
    credentials_path: str,
    token_path: str,
    upload_only: bool = False,
    comment_only: bool = False,
    force_comment: bool = False,
) -> None:
    """
    アップロードパイプライン + コメントワーカーを実行する。

    force_comment=True のとき、コメントワーカーの公開時間ウィンドウチェックをスキップする。
    UIから手動実行する場合に使う。
    """
    if not comment_only:
        logger.info("--- アップロードパイプライン ---")
        import upload_pipeline
        upload_pipeline.run(
            channel_name=channel_name,
            credentials_path=credentials_path,
            token_path=token_path,
        )

    if not upload_only:
        logger.info("--- コメントワーカー ---")
        import comment_worker
        comment_worker.run(
            channel_name=channel_name,
            credentials_path=credentials_path,
            token_path=token_path,
            force=force_comment,
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="YouTube Shorts 自動アップローダー"
    )
    parser.add_argument(
        "--credentials",
        default=CREDENTIALS_PATH,
        help=f"OAuth2 認証情報 JSON のパス（デフォルト: {CREDENTIALS_PATH}）",
    )
    parser.add_argument(
        "--token",
        default=TOKEN_PATH,
        help=f"トークン JSON のパス（デフォルト: {TOKEN_PATH}）",
    )
    parser.add_argument("--upload-only", action="store_true", help="アップロードのみ実行")
    parser.add_argument("--comment-only", action="store_true", help="コメント投稿のみ実行")
    args = parser.parse_args()

    # トークンファイルのstem（拡張子なしファイル名）をチャンネル名として使用
    # 例: OAuth/Token/mitimiti.json → "mitimiti"
    channel_name = Path(args.token).stem
    logger.info(f"チャンネル: {channel_name}  トークン: {args.token}")

    cmd_run(
        channel_name=channel_name,
        credentials_path=args.credentials,
        token_path=args.token,
        upload_only=args.upload_only,
        comment_only=args.comment_only,
    )


if __name__ == "__main__":
    main()
