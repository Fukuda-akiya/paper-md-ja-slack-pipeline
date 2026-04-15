"""設定・環境変数管理"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).parent.parent
OUTPUTS_DIR = BASE_DIR / "outputs"
TMP_DIR = BASE_DIR / "tmp"
LOGS_DIR = BASE_DIR / "logs"

OUTPUTS_DIR.mkdir(exist_ok=True)
TMP_DIR.mkdir(exist_ok=True)
LOGS_DIR.mkdir(exist_ok=True)

ANTHROPIC_API_KEY: str = os.environ.get("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL: str = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-6")

# --- Gemini ---
GEMINI_API_KEY: str = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL: str = os.environ.get("GEMINI_MODEL", "gemini-1.5-flash")

# --- 翻訳バックエンド: "anthropic" | "gemini" ---
TRANSLATION_BACKEND: str = os.environ.get("TRANSLATION_BACKEND", "anthropic")

# --- Slack ---
SLACK_BOT_TOKEN: str = os.environ.get("SLACK_BOT_TOKEN", "")
SLACK_APP_TOKEN: str = os.environ.get("SLACK_APP_TOKEN", "")

_raw_allowed = os.environ.get("SLACK_ALLOWED_USER_IDS", "")
SLACK_ALLOWED_USER_IDS: list[str] = (
    [uid.strip() for uid in _raw_allowed.split(",") if uid.strip()]
    if _raw_allowed.strip()
    else []
)

SLACK_MAX_FILE_MB: int = int(os.environ.get("SLACK_MAX_FILE_MB", "10"))

# --- その他 ---
DEFAULT_LOCALE: str = os.environ.get("DEFAULT_LOCALE", "ja-JP")
MAX_CHARS_PER_CHUNK: int = int(os.environ.get("MAX_CHARS_PER_CHUNK", "6000"))
