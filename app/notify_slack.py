"""Slack DM通知（セキュア版）

セキュリティ原則:
- トークンは env からのみ取得。ログ・例外に生値を出さない
- 送信先は SLACK_ALLOWED_USER_IDS ホワイトリストで制限
- 監査ログ (logs/notify_audit.log) に 1-line JSON で記録
- 認可エラーは即失敗（リトライしない）
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from rich.console import Console
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError
from tenacity import (
    RetryCallState,
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from app.config import (
    LOGS_DIR,
    SLACK_ALLOWED_USER_IDS,
    SLACK_BOT_TOKEN,
    SLACK_MAX_FILE_MB,
)
from app.metadata import PaperMetadata

console = Console(stderr=True)

# 認可エラーコード: これらはリトライせず即失敗
_AUTH_ERROR_CODES: frozenset[str] = frozenset(
    {
        "invalid_auth",
        "not_authed",
        "account_inactive",
        "token_revoked",
        "token_rotated",
        "missing_scope",
        "cannot_auth_user",
    }
)

# 監査ログファイル
_AUDIT_LOG_PATH: Path = LOGS_DIR / "notify_audit.log"

# ------------------------------------------------------------------ #
#  セキュリティユーティリティ                                          #
# ------------------------------------------------------------------ #

def mask_token(token: str) -> str:
    """トークンをマスク表示用に変換。ログ出力専用。"""
    if not token:
        return "(empty)"
    # "xoxb-XXXX-..." → "xoxb-***"
    prefix_match = re.match(r"^(xox[a-z]-[^-]{1,6}-?)", token)
    if prefix_match:
        return prefix_match.group(1) + "***"
    # 形式不明な場合は先頭4文字のみ
    return token[:4] + "***"


def _check_allowed_user(user_id: str) -> None:
    """ホワイトリスト検証。NG なら ValueError を送出。"""
    if not SLACK_ALLOWED_USER_IDS:
        raise ValueError(
            "SLACK_ALLOWED_USER_IDS が設定されていません。"
            " .env に許可ユーザーIDをカンマ区切りで設定してください。"
        )
    if user_id not in SLACK_ALLOWED_USER_IDS:
        raise PermissionError(
            f"ユーザー '{user_id}' は送信許可リストに含まれていません。"
            " SLACK_ALLOWED_USER_IDS を確認してください。"
        )


# ------------------------------------------------------------------ #
#  Slack クライアント                                                  #
# ------------------------------------------------------------------ #

def _get_client() -> WebClient:
    """WebClient を生成。トークン未設定なら即 RuntimeError。"""
    if not SLACK_BOT_TOKEN:
        raise RuntimeError(
            "SLACK_BOT_TOKEN が設定されていません。.env を確認してください。"
        )
    return WebClient(token=SLACK_BOT_TOKEN)


def _is_auth_error(exc: Exception) -> bool:
    if isinstance(exc, SlackApiError):
        return exc.response.get("error", "") in _AUTH_ERROR_CODES
    return False


def _should_retry(exc: Exception) -> bool:
    """tenacity 用: 認可エラーはリトライしない。"""
    return not _is_auth_error(exc)


def _log_retry(retry_state: RetryCallState) -> None:
    exc = retry_state.outcome.exception() if retry_state.outcome else None
    console.log(
        f"[yellow]Slack API リトライ {retry_state.attempt_number}回目[/]"
        + (f": {type(exc).__name__}" if exc else "")
    )


_slack_retry = retry(
    retry=retry_if_exception(_should_retry),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10),
    before_sleep=_log_retry,
    reraise=True,
)


@_slack_retry
def _open_dm(client: WebClient, user_id: str) -> str:
    """DM チャンネルIDを開く（リトライ付き）。"""
    resp = client.conversations_open(users=[user_id])
    return resp["channel"]["id"]


@_slack_retry
def _post_message(client: WebClient, channel_id: str, text: str) -> None:
    """chat.postMessage（リトライ付き）。"""
    client.chat_postMessage(channel=channel_id, text=text)


# ------------------------------------------------------------------ #
#  ファイル検証                                                        #
# ------------------------------------------------------------------ #

def _validate_files(file_paths: list[str], max_mb: int = SLACK_MAX_FILE_MB) -> list[Path]:
    """
    ファイルリストを検証して Path リストを返す。
    - 空リストはエラー
    - 存在しないファイルはエラー
    - サイズ超過ファイルは除外してログ
    """
    if not file_paths:
        raise ValueError("送信するファイルが指定されていません。")

    paths: list[Path] = []
    max_bytes = max_mb * 1024 * 1024
    for fp in file_paths:
        p = Path(fp)
        if not p.exists():
            raise FileNotFoundError(f"送信対象ファイルが見つかりません: {p}")
        size = p.stat().st_size
        if size > max_bytes:
            console.log(
                f"[yellow]ファイルサイズ超過 ({size/1024/1024:.1f} MB > {max_mb} MB),"
                f" テキスト通知に切り替え: {p.name}[/]"
            )
            return []  # 1ファイルでも超過したら全添付を諦める
        paths.append(p)
    return paths


# ------------------------------------------------------------------ #
#  メッセージ組み立て                                                  #
# ------------------------------------------------------------------ #

def _build_summary(
    title: str,
    paper_meta: dict,
    elapsed_sec: float,
    file_names: list[str],
) -> str:
    author = paper_meta.get("first_author") or "不明"
    journal = paper_meta.get("journal") or "不明"
    year = paper_meta.get("year") or "不明"
    file_list = "\n".join(f"  • `{n}`" for n in file_names)
    return (
        f":page_facing_up: *論文処理完了*\n\n"
        f"*タイトル:* {title or '(タイトル不明)'}\n"
        f"*第一著者:* {author} / *ジャーナル:* {journal} / *年:* {year}\n"
        f"*処理時間:* {elapsed_sec:.1f}秒\n\n"
        f"*生成ファイル:*\n{file_list}"
    )


# 後方互換: PaperMetadata オブジェクト用
def _build_message(
    meta: PaperMetadata,
    files: list[Path],
    elapsed: float,
) -> str:
    return _build_summary(
        title=meta.title,
        paper_meta={
            "first_author": meta.first_author,
            "journal": meta.journal,
            "year": meta.year,
        },
        elapsed_sec=elapsed,
        file_names=[f.name for f in files],
    )


# ------------------------------------------------------------------ #
#  ファイルアップロード / フォールバック                               #
# ------------------------------------------------------------------ #

def _upload_files(
    client: WebClient,
    channel_id: str,
    paths: list[Path],
    initial_comment: str,
) -> bool:
    """files_upload_v2 で添付。成功: True / 失敗: False。"""
    if not paths:
        return False
    file_uploads = [
        {"file": str(p), "filename": p.name, "title": p.name}
        for p in paths
    ]
    try:
        client.files_upload_v2(
            channel=channel_id,
            file_uploads=file_uploads,
            initial_comment=initial_comment,
        )
        console.log(f"[green]Slack ファイル添付完了[/] ({len(file_uploads)} ファイル)")
        return True
    except SlackApiError as exc:
        if _is_auth_error(exc):
            raise  # 認可エラーは上位に伝播
        console.log(
            f"[yellow]files_upload_v2 失敗 (code={exc.response.get('error')}),"
            " テキスト通知にフォールバック[/]"
        )
        return False
    except Exception as exc:
        console.log(f"[yellow]ファイル添付で予期しない例外 ({exc}), フォールバック[/]")
        return False


def _send_fallback(
    client: WebClient,
    channel_id: str,
    summary: str,
    file_paths: list[str],
) -> None:
    """添付失敗時のテキストフォールバック通知。"""
    paths_text = "\n".join(f"  • `{p}`" for p in file_paths)
    text = (
        summary
        + "\n\n:warning: *ファイル添付に失敗しました。ローカル保存先:*\n"
        + paths_text
    )
    _post_message(client, channel_id, text)
    console.log("[green]Slack テキスト通知（フォールバック）完了[/]")


# ------------------------------------------------------------------ #
#  監査ログ                                                            #
# ------------------------------------------------------------------ #

def _write_audit_log(
    slack_user: str,
    paper_id: str,
    sent_files: list[str],
    status: str,  # "success" | "fallback" | "failed"
) -> None:
    """
    logs/notify_audit.log に 1-line JSON で追記。
    論文本文・トークンは一切含めない。
    """
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "slack_user": slack_user,
        "paper_id": paper_id,
        "sent_files": sent_files,
        "status": status,
    }
    try:
        with _AUDIT_LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError as exc:
        console.log(f"[yellow]監査ログ書き込み失敗: {exc}[/]")


def _derive_paper_id(file_paths: list[str]) -> str:
    """ファイル名から paper_id を導出（最初のファイルのステム前半部分）。"""
    if not file_paths:
        return "unknown"
    stem = Path(file_paths[0]).stem  # e.g. "Smith_Nature_2024.en"
    # ".en", ".ja", ".bilingual" サフィックスを除く
    for lang in (".en", ".ja", ".bilingual"):
        if stem.endswith(lang):
            return stem[: -len(lang)]
    return stem


# ------------------------------------------------------------------ #
#  公開インターフェース                                                #
# ------------------------------------------------------------------ #

def send_results_dm(
    slack_user: str,
    title: str,
    paper_meta: dict,
    file_paths: list[str],
    elapsed_sec: float,
    error: Optional[str] = None,
) -> None:
    """
    生成済みMarkdownを指定ユーザーへ DM 送信する。

    Args:
        slack_user:  Slack ユーザーID (例: "U0123456789")
        title:       論文タイトル
        paper_meta:  {"first_author": str, "journal": str, "year": str}
        file_paths:  送信するファイルパスのリスト
        elapsed_sec: パイプライン処理時間（秒）
        error:       エラーメッセージ（None なら正常終了通知）

    Raises:
        ValueError:      SLACK_ALLOWED_USER_IDS 未設定
        PermissionError: slack_user がホワイトリスト外
        RuntimeError:    SLACK_BOT_TOKEN 未設定
    """
    # ---- 1. ホワイトリスト検証（最優先） ----
    _check_allowed_user(slack_user)

    client = _get_client()
    paper_id = _derive_paper_id(file_paths)
    status = "failed"

    try:
        channel_id = _open_dm(client, slack_user)
    except SlackApiError as exc:
        err_code = exc.response.get("error", "unknown")
        # トークン生値をログに出さない
        raise RuntimeError(
            f"Slack DM チャンネルオープン失敗 (code={err_code})。"
            f" Bot Token ({mask_token(SLACK_BOT_TOKEN)}) と権限を確認してください。"
        ) from exc

    # ---- 2. エラー通知パス ----
    if error:
        try:
            _post_message(
                client,
                channel_id,
                f":x: *論文処理失敗*\n\nエラー概要:\n```{error}```",
            )
            status = "failed"
        except Exception as exc:
            console.log(f"[red]エラー通知送信失敗: {type(exc).__name__}[/]")
        finally:
            _write_audit_log(slack_user, paper_id, [], status)
        return

    # ---- 3. ファイル検証 ----
    try:
        valid_paths = _validate_files(file_paths)
    except (ValueError, FileNotFoundError) as exc:
        _write_audit_log(slack_user, paper_id, [], "failed")
        raise

    file_names = [p.name for p in valid_paths] if valid_paths else [
        Path(fp).name for fp in file_paths
    ]
    summary = _build_summary(title, paper_meta, elapsed_sec, file_names)

    # ---- 4. ファイル添付（失敗時フォールバック） ----
    if valid_paths and _upload_files(client, channel_id, valid_paths, summary):
        status = "success"
        _write_audit_log(slack_user, paper_id, file_names, status)
    else:
        try:
            _send_fallback(client, channel_id, summary, file_paths)
            status = "fallback"
        except Exception as exc:
            console.log(f"[red]フォールバック通知失敗: {type(exc).__name__}[/]")
            status = "failed"
        _write_audit_log(slack_user, paper_id, file_names, status)


# ------------------------------------------------------------------ #
#  後方互換ラッパー（main.py _handle_error などで利用）               #
# ------------------------------------------------------------------ #

def send_notification(
    user_id: str,
    meta: PaperMetadata,
    output_files: list[Path],
    elapsed: float,
    error: Optional[str] = None,
) -> None:
    """後方互換ラッパー。内部で send_results_dm を呼び出す。"""
    send_results_dm(
        slack_user=user_id,
        title=meta.title,
        paper_meta={
            "first_author": meta.first_author,
            "journal": meta.journal,
            "year": meta.year,
        },
        file_paths=[str(p) for p in output_files],
        elapsed_sec=elapsed,
        error=error,
    )
