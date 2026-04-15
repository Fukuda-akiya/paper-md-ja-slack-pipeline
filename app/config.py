"""設定・環境変数管理"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).parent.parent
OUTPUTS_DIR = BASE_DIR / "outputs"
TMP_DIR = BASE_DIR / "tmp"

OUTPUTS_DIR.mkdir(exist_ok=True)
TMP_DIR.mkdir(exist_ok=True)

ANTHROPIC_API_KEY: str = os.environ.get("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL: str = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-6")
SLACK_BOT_TOKEN: str = os.environ.get("SLACK_BOT_TOKEN", "")
SLACK_APP_TOKEN: str = os.environ.get("SLACK_APP_TOKEN", "")
DEFAULT_LOCALE: str = os.environ.get("DEFAULT_LOCALE", "ja-JP")
MAX_CHARS_PER_CHUNK: int = int(os.environ.get("MAX_CHARS_PER_CHUNK", "6000"))
