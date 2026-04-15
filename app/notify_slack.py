"""Slack DM通知"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

from rich.console import Console
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from app.config import SLACK_BOT_TOKEN
from app.metadata import PaperMetadata

console = Console(stderr=True)


def _get_client() -> WebClient:
    if not SLACK_BOT_TOKEN:
        raise RuntimeError("SLACK_BOT_TOKEN が設定されていません")
    return WebClient(token=SLACK_BOT_TOKEN)


def _open_dm(client: WebClient, user_id: str) -> str:
    """DMチャンネルIDを開く"""
    resp = client.conversations_open(users=[user_id])
    return resp["channel"]["id"]


def _build_message(
    meta: PaperMetadata,
    files: list[Path],
    elapsed: float,
) -> str:
    title = meta.title or "(タイトル不明)"
    author = meta.first_author or "不明"
    journal = meta.journal or "不明"
    year = meta.year or "不明"
    file_list = "\n".join(f"  • `{f.name}`" for f in files)
    elapsed_str = f"{elapsed:.1f}秒"

    return (
        f":page_facing_up: *論文処理完了*\n\n"
        f"*タイトル:* {title}\n"
        f"*第一著者:* {author} / *ジャーナル:* {journal} / *年:* {year}\n"
        f"*処理時間:* {elapsed_str}\n\n"
        f"*生成ファイル:*\n{file_list}"
    )


def send_notification(
    user_id: str,
    meta: PaperMetadata,
    output_files: list[Path],
    elapsed: float,
    error: Optional[str] = None,
) -> None:
    """Slack DMに完了通知を送信。失敗時もエラー概要をDM送信"""
    client = _get_client()

    try:
        channel_id = _open_dm(client, user_id)
    except SlackApiError as e:
        console.log(f"[red]Slack DM チャンネルオープン失敗[/]: {e}")
        return

    if error:
        _send_text(client, channel_id, f":x: *論文処理失敗*\n\nエラー:\n```{error}```")
        return

    message_text = _build_message(meta, output_files, elapsed)

    # ファイル添付を試みる
    uploaded = _try_upload_files(client, channel_id, output_files, message_text)
    if not uploaded:
        # テキスト通知にフォールバック
        paths_text = "\n".join(f"  • `{f}`" for f in output_files)
        fallback = message_text + f"\n\n*保存先パス:*\n{paths_text}"
        _send_text(client, channel_id, fallback)


def _send_text(client: WebClient, channel_id: str, text: str) -> None:
    try:
        client.chat_postMessage(channel=channel_id, text=text)
        console.log("[green]Slack テキスト通知送信完了[/]")
    except SlackApiError as e:
        console.log(f"[red]Slack テキスト送信失敗[/]: {e}")


def _try_upload_files(
    client: WebClient,
    channel_id: str,
    files: list[Path],
    initial_comment: str,
) -> bool:
    """files_upload_v2 でファイルを添付。成功したらTrue"""
    if not files:
        return False

    try:
        # files_upload_v2: 複数ファイルを一度に送る
        file_uploads = [
            {
                "file": str(f),
                "filename": f.name,
                "title": f.name,
            }
            for f in files
            if f.exists()
        ]
        if not file_uploads:
            return False

        client.files_upload_v2(
            channel=channel_id,
            file_uploads=file_uploads,
            initial_comment=initial_comment,
        )
        console.log(f"[green]Slack ファイル添付送信完了[/] ({len(file_uploads)}ファイル)")
        return True
    except SlackApiError as e:
        console.log(f"[yellow]ファイル添付失敗 ({e}), テキスト通知にフォールバック[/]")
        return False
    except Exception as e:
        console.log(f"[yellow]ファイル添付例外 ({e}), テキスト通知にフォールバック[/]")
        return False
