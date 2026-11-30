# YouTube Shorts 自動アップローダー

動画ファイルと投稿設定を所定のフォルダに置くだけで、YouTube Shorts への予約投稿と公開後コメントの自動投稿を行うシステムです。

---

## 特徴

- **3層アーキテクチャ** — 制作資産（scripts）・完成物（video）・投稿設定（upload_config）を明確に分離
- **ループなし・デーモンなし** — Windows タスクスケジューラーで定期実行するだけ
- **API コール最小化** — 公開時間の前10分〜後15分間だけステータスを確認
- **複数チャンネル対応** — トークンファイルを指定するだけでチャンネルを切り替え
- **重複防止** — `status.json` で状態管理し、二重アップロード・二重コメントを防ぐ
- **`privacy_status` 固定** — 常に `private` で予約投稿。AIに書かせない
- **他システムからも利用可能** — `youtube_api.py` を直接インポートして使える

---

## アーキテクチャ

### 3層の役割分担

| 層 | ファイル | 誰向け？ | 責務 |
|---|---|---|---|
| ① 制作資産 | `scripts/YYYYMMDD_NNN_script.json` | 動画制作システム | どういう動画を作るか |
| ② 完成物 | `video.mp4` | アップロードシステム | アップロード対象 |
| ③ 投稿設定 | `upload_config.json` | アップロードシステム | **どう投稿するか** |

> **重要**: `upload_config.json` だけをアップロードシステムが読みます。`scripts/` は投稿システムが一切触りません。

---

## ディレクトリ構成

```
youtube-shorts-uploader/        ← プロジェクトルート（ローカル）
│
├── auth.py                     ← 【最初に実行】チャンネルのトークンを取得
├── requirements.txt
├── .env                        ← 環境変数
│
├── src/
│   ├── main.py                 ← エントリーポイント（タスクスケジューラーから呼ぶ）
│   ├── upload_pipeline.py      ← アップロード処理
│   ├── comment_worker.py       ← 公開後コメント投稿
│   ├── youtube_api.py          ← YouTube API ラッパー
│   ├── config.py               ← パス・設定管理
│   ├── models.py               ← データモデル（Pydantic）
│   ├── validator.py            ← バリデーション
│   ├── metadata_builder.py     ← メタデータ変換
│   └── logger.py               ← ログ設定
│
├── OAuth/
│   ├── client_secret_***.json  ← Google Cloud からDLした OAuth クライアント認証情報
│   └── Token/
│       ├── mitimiti.json       ← チャンネルごとのトークン（auth.py で生成）
│       ├── buzz.json
│       └── taboo.json
│
├── scripts/                    ← ① 制作資産（投稿システムは読まない）
│   ├── 20260505_001_script.json
│   └── 20260510_002_script.json
│
└── logs/
    └── uploader.log            ← 実行ログ（自動生成）


G:\マイドライブ\youtube\uploader\   ← ② ③ コンテンツ置き場（Gドライブ）
│
├── mitimiti\
│   ├── inbox\                  ← ★ ここに動画フォルダを置く
│   │   └── 20260510_001\
│   │       ├── video.mp4
│   │       └── upload_config.json
│   ├── processing\             ← 処理中（自動管理）
│   ├── completed\              ← 処理済み（自動管理）
│   └── failed\                 ← 失敗（自動管理）
│
├── buzz\
│   └── inbox\ ...
│
└── taboo\
    └── inbox\ ...
```

---

## セットアップ

### 1. 依存ライブラリのインストール

```bash
pip install -r requirements.txt
```

---

### 2. Google Cloud で OAuth クライアントを作成する（初回のみ）

1. [Google Cloud Console](https://console.cloud.google.com/) でプロジェクトを選択（または新規作成）
2. **「APIとサービス」→「有効な API とサービス」** を開き、**「YouTube Data API v3」** を有効化
3. **「APIとサービス」→「認証情報」→「認証情報を作成」→「OAuth クライアント ID」**
4. アプリケーションの種類: **「デスクトップアプリ」** を選択して作成
5. **「JSON をダウンロード」** で認証情報ファイルをダウンロード
6. ダウンロードしたファイルを `OAuth/` フォルダに配置

   ```
   OAuth/
   └── client_secret_977899163813-xxxx.apps.googleusercontent.com.json
   ```

7. **OAuth 同意画面**（「APIとサービス」→「OAuth 同意画面」）でテストユーザーにアップロード対象アカウントを追加

---

### 3. `.env` ファイルを設定する

```env
# OAuth クライアント認証情報 JSON のパス（プロジェクトルートからの相対パス）
YT_CREDENTIALS_PATH="OAuth\client_secret_977899163813-xxxx.apps.googleusercontent.com.json"

# Gドライブのアップローダーベースパス
GDRIVE_UPLOADER_BASE="G:\マイドライブ\youtube\uploader"
```

---

### 4. チャンネルのトークンを取得する（チャンネル追加のたびに実行）

```bash
# チャンネル名に対応したファイル名で直接保存する（推奨）
python auth.py --output OAuth\Token\mitimiti.json
python auth.py --output OAuth\Token\buzz.json
python auth.py --output OAuth\Token\taboo.json
```

実行するとブラウザが開くので、対象チャンネルの Google アカウントでログインしてください。  
ログイン完了後、指定したパスにトークンファイルが生成されます。

> **チャンネル名 = トークンファイル名（拡張子なし）** です。  
> `mitimiti.json` → チャンネル名 `mitimiti` → Gドライブの `mitimiti/` フォルダに対応します。

---

### 5. Gドライブにフォルダを作成する

各チャンネルの `inbox/` フォルダを手動で作成してください（`processing/` 等は自動生成されます）。

```
G:\マイドライブ\youtube\uploader\
├── mitimiti\
│   └── inbox\          ← これを作る
├── buzz\
│   └── inbox\          ← これを作る
└── taboo\
    └── inbox\          ← これを作る
```

---

## 動画のアップロード手順

### 1. コンテンツフォルダを作成する

アップロードしたいチャンネルの `inbox/` 内にフォルダを作ります。

```
G:\マイドライブ\youtube\uploader\mitimiti\inbox\
└── 20260510_001\
    ├── video.mp4            ← アップロードする動画
    └── upload_config.json   ← 投稿設定
```

---

### 2. `upload_config.json` を作成する

```json
{
  "channel": "mitimiti",
  "title": "NISAで損する人の特徴3選",
  "description": "投資初心者向け解説です。",
  "tags": ["NISA", "投資", "お金"],
  "publish_at": "2026-05-10T21:00:00+09:00",
  "comment": {
    "enabled": true,
    "text": "💬 質問はコメントへどうぞ！保存して後で見返してください。"
  }
}
```

#### フィールドの説明

| フィールド | 必須 | 説明 |
|---|---|---|
| `channel` | ✅ | チャンネル名（トークンファイル名と一致させる） |
| `title` | ✅ | 動画タイトル（100文字以内） |
| `description` | | 説明欄（`#shorts` が含まれていなければ自動追加） |
| `tags` | | タグのリスト |
| `publish_at` | ✅ | 予約投稿日時（ISO 8601形式・タイムゾーン付き） |
| `comment.enabled` | | `true` にすると公開後にコメントを自動投稿 |
| `comment.text` | | 投稿するコメント本文 |

> **AIに書かせない項目**（システム側で固定）:  
> `privacy_status` = 常に `"private"` / `#shorts` 自動付与 / `made_for_kids` / `category_id`

---

### 3. アップロードを実行する

```bash
# チャンネル「mitimiti」に投稿
python src/main.py --token OAuth\Token\mitimiti.json

# チャンネル「buzz」に投稿
python src/main.py --token OAuth\Token\buzz.json

# チャンネル「taboo」に投稿
python src/main.py --token OAuth\Token\taboo.json
```

実行後、フォルダは自動的に `processing/` → `completed/` に移動します。

---

## コメント自動投稿の仕組み

予約投稿の場合、動画が公開されるまでコメントを投稿できません。  
そのため、**公開時間の前10分〜後15分間だけ** YouTube API で公開確認を行います。

```
公開時刻 21:00 の場合:
  20:50 〜 21:15 の間だけ API で公開ステータスを確認
  → 公開済みであればコメントを投稿
  → それ以外の時間は API コールなし（節約）
```

---

## Windows タスクスケジューラーの設定

5分ごとに `main.py` を実行するよう設定してください。

1. 「タスクスケジューラー」を開く
2. 「タスクの作成」をクリック
3. 「トリガー」→ 「新規」→ 「繰り返し間隔: 5分」に設定
4. 「操作」→ 「新規」→ 以下を設定:

| 項目 | 値 |
|---|---|
| プログラム | `python` |
| 引数 | `src/main.py --token OAuth\Token\mitimiti.json` |
| 開始場所 | `C:\Users\babaz\works\youtube-shorts-uploader` |

複数チャンネルがある場合は、チャンネルごとにタスクを作成してください。

---

## コマンド一覧

```bash
# トークン取得（チャンネルごとに実行）
python auth.py --output OAuth\Token\mitimiti.json

# 全処理実行（アップロード + コメント投稿チェック）
python src/main.py --token OAuth\Token\mitimiti.json

# アップロードのみ
python src/main.py --token OAuth\Token\mitimiti.json --upload-only

# コメント投稿チェックのみ
python src/main.py --token OAuth\Token\mitimiti.json --comment-only

# 認証情報ファイルを明示指定する場合
python src/main.py --credentials OAuth\client_secret_***.json --token OAuth\Token\mitimiti.json
```

---

## ステータス管理

各コンテンツフォルダ内の `status.json` で状態を管理します。

| ステータス | 意味 |
|---|---|
| `pending` | 処理待ち |
| `processing` | アップロード中 |
| `comment_pending` | アップロード済み、コメント投稿待ち |
| `completed` | 完了（コメント投稿済み、またはコメント無効） |
| `failed` | エラー（`error` フィールドに詳細あり） |

**完了時の `status.json` 例:**

```json
{
  "status": "completed",
  "youtube_video_id": "dQw4w9WgXcQ",
  "publish_at": "2026-05-10T21:00:00+09:00",
  "comment_posted": true,
  "completed_at": "2026-05-10T21:03:42.123456+00:00"
}
```

---

## 制作資産の管理（scripts/）

動画制作システムが生成するスクリプトは `scripts/` フォルダで別管理します。  
アップロードシステムはこのフォルダを一切読みません。

```
scripts/
├── 20260505_001_script.json
└── 20260510_002_script.json
```

```json
{
  "theme": "投資",
  "hook": "NISAで損する人の特徴",
  "body": ["積立額を頻繁に変える", "暴落時に売る"],
  "ending": "保存して見返してください"
}
```

---

## 他プロジェクト（mitimiti 等）からの利用

`src/youtube_api.py` はスタンドアローンでインポートして使用できます。

```python
import sys
sys.path.insert(0, r"C:\Users\babaz\works\youtube-shorts-uploader\src")

from youtube_api import YouTubeAPI

api = YouTubeAPI(
    credentials_path=r"C:\Users\babaz\works\youtube-shorts-uploader\OAuth\client_secret_***.json",
    token_path=r"C:\Users\babaz\works\youtube-shorts-uploader\OAuth\Token\mitimiti.json",
)

video_id = api.upload_video(
    video_path="video.mp4",
    title="タイトル",
    description="説明文\n\n#shorts",
    tags=["タグ1", "タグ2"],
    publish_at="2026-05-10T21:00:00+09:00",
    privacy_status="private",
)
```

---

## トラブルシューティング

**「upload_config.json が見つかりません」と表示される**  
→ ファイル名が `upload_config.json` になっているか確認してください（`script.json` ではありません）。

**「認証情報ファイルが見つかりません」と表示される**  
→ `.env` の `YT_CREDENTIALS_PATH` のパスを確認してください。

**「トークンをリフレッシュ中...」の後にエラーが出る**  
→ `auth.py` を再実行してトークンを再取得してください。

**ブラウザでログインしても「アクセスをブロック」と表示される**  
→ Google Cloud の OAuth 同意画面でテストユーザーに対象アカウントを追加してください。

**コメントが投稿されない**  
→ `status.json` の `publish_at` と現在時刻を確認してください。  
　公開時刻の前10分〜後15分以外はAPIを叩きません（仕様）。

**`failed/` にフォルダが移動している**  
→ `status.json` の `error` フィールドと `logs/uploader.log` を確認してください。
