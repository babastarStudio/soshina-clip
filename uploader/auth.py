"""
OAuth2 認証スクリプト

チャンネルごとにこのスクリプトを実行してトークンを取得します。
ブラウザが開くので、対象のGoogleアカウントでログインしてください。

使い方:
    python auth.py                                # OAuth/ 内の token.json に保存
    python auth.py --output OAuth/channel_A.json  # ファイル名を指定して保存

複数チャンネルの登録手順:
    1. python auth.py                  → ブラウザでチャンネルAにログイン
    2. OAuth/token.json を OAuth/channel_A.json にリネーム
    3. python auth.py                  → ブラウザでチャンネルBにログイン
    4. OAuth/token.json を OAuth/channel_B.json にリネーム
    5. 以降、main.py --token OAuth/channel_A.json のように指定して使用
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# src/ をパスに追加
sys.path.insert(0, str(Path(__file__).parent / "src"))

from dotenv import load_dotenv

load_dotenv()

try:
    from google_auth_oauthlib.flow import InstalledAppFlow
except ImportError:
    print("❌ Google APIライブラリが必要です:")
    print("   pip install google-api-python-client google-auth-oauthlib google-auth-httplib2")
    sys.exit(1)

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="YouTube OAuth2 認証 - チャンネルごとのトークンを取得します"
    )
    parser.add_argument(
        "--credentials",
        help="OAuth2 認証情報 JSON のパス（省略時: .env の YT_CREDENTIALS_PATH）",
    )
    parser.add_argument(
        "--output",
        help="トークン保存先パス（省略時: 認証情報と同じディレクトリの token.json）",
    )
    args = parser.parse_args()

    # 認証情報ファイルを特定
    credentials_path = args.credentials or os.environ.get("YT_CREDENTIALS_PATH")
    if not credentials_path:
        print("❌ 認証情報ファイルが指定されていません。")
        print("   .env に YT_CREDENTIALS_PATH を設定するか --credentials で指定してください。")
        sys.exit(1)
    if not os.path.exists(credentials_path):
        print(f"❌ 認証情報ファイルが見つかりません: {credentials_path}")
        sys.exit(1)

    # 出力先を決定
    if args.output:
        token_path = args.output
    else:
        cred_dir = os.path.dirname(os.path.abspath(credentials_path))
        token_path = os.path.join(cred_dir, "token.json")

    print("=" * 50)
    print("  YouTube OAuth2 認証")
    print("=" * 50)
    print(f"認証情報: {credentials_path}")
    print(f"トークン保存先: {token_path}")
    print()
    print("ブラウザが開きます。対象のGoogleアカウントでログインしてください。")
    print("（ログイン完了後、このウィンドウに戻ってください）")
    print()

    flow = InstalledAppFlow.from_client_secrets_file(credentials_path, SCOPES)
    creds = flow.run_local_server(port=0)

    tok_dir = os.path.dirname(token_path)
    if tok_dir:
        os.makedirs(tok_dir, exist_ok=True)
    with open(token_path, "w", encoding="utf-8") as f:
        f.write(creds.to_json())

    print()
    print(f"✅ トークンを保存しました: {token_path}")
    print()
    print("次のステップ:")
    print(f"  別のチャンネルを追加する場合は、このファイルをリネームしてから")
    print(f"  再度このスクリプトを実行してください。")
    print()
    print("アップロード時の使い方:")
    print(f"  python src/main.py --token {token_path}")


if __name__ == "__main__":
    main()
