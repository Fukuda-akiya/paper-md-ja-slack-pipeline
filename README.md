# paper-jp

論文PDF の取得・Markdown変換・日本語翻訳・Slack DM通知を一貫で実行するCLIパイプライン。

## 機能

- **入力**: PDF URL / arXiv URL / DOI（将来: 自然言語クエリ）
- **出力**:
  - `{author}_{journal}_{year}.en.md` — 原文Markdown
  - `{author}_{journal}_{year}.ja.md` — 日本語Markdown
  - `{author}_{journal}_{year}.bilingual.md` — 対訳Markdown
- **Slack DM** で完了通知（ファイル添付 or パス通知）
- 全出力ファイルに **Notionトグル見出し形式** を適用済み

---

## セットアップ

### 1. Python 環境

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -e ".[dev,pdfplumber,search]"

# marker-pdf を使う場合（高品質変換、GPU推奨）
pip install -e ".[marker]"
```

### 2. 環境変数

```bash
cp .env.example .env
```

`.env` を編集:

```
ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_MODEL=claude-sonnet-4-6
SLACK_BOT_TOKEN=xoxb-...
SLACK_APP_TOKEN=xapp-...
```

---

## Slack App 作成手順

1. [api.slack.com/apps](https://api.slack.com/apps) → **Create New App** → From scratch
2. **OAuth & Permissions** → **Bot Token Scopes** に以下を追加:
   - `chat:write` — メッセージ送信
   - `files:write` — ファイル添付
   - `im:write` — DM チャンネルオープン
   - `users:read` — ユーザー情報（任意）
3. **Install to Workspace** → `xoxb-...` トークンを `.env` の `SLACK_BOT_TOKEN` に設定
4. **Socket Mode** を有効にして App-Level Token (`xapp-...`) を `SLACK_APP_TOKEN` に設定（任意）
5. DM 受信ユーザーの **User ID** を確認（プロフィール → 「メンバーIDをコピー」）

---

## 実行例

### arXiv URLから処理

```bash
python -m app.main run \
  --source "https://arxiv.org/abs/2401.12345" \
  --slack-user "U0123456789"
```

### DOIから処理

```bash
python -m app.main run \
  --source "10.1038/s41467-024-53615-5" \
  --slack-user "U0123456789"
```

### PDF URLから処理

```bash
python -m app.main run \
  --source "https://example.com/paper.pdf" \
  --no-slack
```

### 自然言語クエリで検索→処理

```bash
python -m app.main run \
  --query "RAG retrieval augmented generation survey 2024" \
  --slack-user "U0123456789"
```

### Makefileショートカット

```bash
make run SOURCE="10.1038/s41467-024-53615-5" SLACK_USER="U0123456789"
make run-no-slack SOURCE="https://arxiv.org/abs/2401.12345"
make run-query QUERY="attention mechanism transformer" SLACK_USER="U0123456789"
```

---

## 出力ファイル命名規則

```
{first_author}_{journal}_{year}.{lang}.md
```

| フィールド | 内容 | デフォルト |
|-----------|------|-----------|
| `first_author` | 第一著者の姓（ASCII正規化） | `UnknownAuthor` |
| `journal` | ジャーナル名 | `preprint` または `arXiv` |
| `year` | 発行年 | `unknownyear` |
| `lang` | `en` / `ja` / `bilingual` | — |

- 使用文字: `[A-Za-z0-9._-]` のみ
- 同名衝突時: `_v2`, `_v3`, ... を付与

### 例

```
Smith_Nature_2024.en.md
Smith_Nature_2024.ja.md
Smith_Nature_2024.bilingual.md
Vaswani_arXiv_2017.en.md
```

---

## Notion への貼り付け

各Markdownファイルはこのツールが**Notionトグル見出し形式**に変換済みです。

### 貼り付け方法

1. Notionページを開く
2. `/` コマンド → **Markdown & CSV のインポート** を選択
3. 生成した `.md` ファイルをアップロード

または:

1. `.md` ファイルの内容をコピー
2. Notionページに貼り付け（Notionが見出しとインデントを自動認識）

### 注意点

- 見出し配下の本文は2スペースインデントで表現されています
- Notionのトグル機能は、見出し行をクリックすることで展開・折りたたみ可能です
- 数式（`$...$`, `$$...$$`）は Notion の数式ブロックに手動変換が必要な場合があります
- テーブルは Notionのテーブルとして認識されます

---

## テスト

```bash
make test
# または
pytest tests/ -v
```

テスト項目:
- DOI/URL/arXiv ID 判定
- メタデータ解決とファイル名正規化
- Markdownチャンク分割
- Notionトグル見出し変換（見出し配下に本文が入ること）
- bilingual合成
- Slack notifierのモック送信

---

## トラブルシュート

### `marker-pdf` が動かない

marker-pdf は GPU環境でのみ最適動作します。CPU環境では pypdf/pdfplumber にフォールバックします。

```bash
# marker が入っているか確認
python -c "import marker; print('OK')"

# なければインストール
pip install marker-pdf
```

### Slack通知が届かない

1. `SLACK_BOT_TOKEN` が正しいか確認（`xoxb-` で始まる）
2. Bot がワークスペースにインストールされているか確認
3. Botが対象ユーザーへのDMを開く権限（`im:write`）を持っているか確認

### 翻訳が途中で止まる

- `ANTHROPIC_API_KEY` を確認
- チャンクが大きすぎる場合は `MAX_CHARS_PER_CHUNK=3000` に縮小
- Rate limitの場合は自動リトライ（最大4回）が動作します

### メタデータが取得できない

DOI や arXiv IDが含まれないURLの場合、PDFヒューリスティクスが使用されます。
ファイル名に `UnknownAuthor_preprint_unknownyear` が含まれる場合は、手動でリネームしてください。

---

## ディレクトリ構成

```
paper-jp/
├── app/
│   ├── main.py          # CLIエントリポイント（Typer）
│   ├── fetchers.py      # PDF取得
│   ├── metadata.py      # メタデータ解決・ファイル名生成
│   ├── convert.py       # PDF→Markdown変換
│   ├── translate.py     # 日本語翻訳（Anthropic API）
│   ├── notionify.py     # Notionトグル見出し変換
│   ├── compose.py       # bilingual合成・notionify適用
│   ├── notify_slack.py  # Slack DM通知
│   ├── search.py        # 論文検索（arXiv/Crossref）
│   └── config.py        # 設定・環境変数
├── outputs/             # 生成ファイル保存先
├── tmp/                 # 中間ファイル（PDFキャッシュ等）
├── tests/               # pytestテスト
├── pyproject.toml
├── Makefile
├── .env.example
└── README.md
```

---

## TODO

- [ ] LLMによる自然言語クエリからの最適論文選定（現在は1位を自動選択）
- [ ] 参考文献リストの構造化抽出
- [ ] 図表キャプションの翻訳最適化
- [ ] Notion API直接書き込み（`notion-client`）
- [ ] バッチ処理（複数論文の一括処理）
