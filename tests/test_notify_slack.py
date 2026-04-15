"""Slack通知のモックテスト"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch, call
import pytest

from app.metadata import PaperMetadata


class TestSendNotification:
    """send_notification のモックテスト"""

    @patch("app.notify_slack.SLACK_BOT_TOKEN", "xoxb-test-token")
    @patch("app.notify_slack.WebClient")
    def test_sends_dm_on_success(self, MockWebClient, tmp_path: Path):
        from app.notify_slack import send_notification

        # モックの設定
        mock_client = MagicMock()
        MockWebClient.return_value = mock_client
        mock_client.conversations_open.return_value = {"channel": {"id": "DTEST123"}}
        mock_client.files_upload_v2.return_value = {"ok": True}

        # テスト用ファイル作成
        f1 = tmp_path / "Smith_Nature_2024.en.md"
        f1.write_text("# Test")

        meta = PaperMetadata(
            title="Test Paper",
            first_author="Smith",
            journal="Nature",
            year="2024",
        )

        send_notification("U123", meta, [f1], elapsed=10.5)

        # conversations_open が呼ばれたこと
        mock_client.conversations_open.assert_called_once_with(users=["U123"])
        # files_upload_v2 または chat_postMessage が呼ばれたこと
        assert (
            mock_client.files_upload_v2.called
            or mock_client.chat_postMessage.called
        )

    @patch("app.notify_slack.SLACK_BOT_TOKEN", "xoxb-test-token")
    @patch("app.notify_slack.WebClient")
    def test_sends_error_dm_on_error(self, MockWebClient):
        from app.notify_slack import send_notification

        mock_client = MagicMock()
        MockWebClient.return_value = mock_client
        mock_client.conversations_open.return_value = {"channel": {"id": "DTEST123"}}

        meta = PaperMetadata()
        send_notification("U123", meta, [], elapsed=1.0, error="テストエラー")

        mock_client.chat_postMessage.assert_called_once()
        call_kwargs = mock_client.chat_postMessage.call_args
        # エラーメッセージが含まれること
        text_arg = call_kwargs[1].get("text", "") or call_kwargs[0][0] if call_kwargs[0] else ""
        # argsかkwargsのtextにエラー文字列が含まれること
        assert "テストエラー" in str(call_kwargs)

    @patch("app.notify_slack.SLACK_BOT_TOKEN", "xoxb-test-token")
    @patch("app.notify_slack.WebClient")
    def test_fallback_to_text_on_upload_failure(self, MockWebClient, tmp_path: Path):
        from app.notify_slack import send_notification
        from slack_sdk.errors import SlackApiError

        mock_client = MagicMock()
        MockWebClient.return_value = mock_client
        mock_client.conversations_open.return_value = {"channel": {"id": "DTEST123"}}
        # ファイルアップロード失敗
        mock_client.files_upload_v2.side_effect = SlackApiError(
            message="not_allowed", response={"ok": False, "error": "not_allowed"}
        )

        f1 = tmp_path / "Smith_Nature_2024.en.md"
        f1.write_text("# Test")

        meta = PaperMetadata(first_author="Smith", journal="Nature", year="2024")
        send_notification("U123", meta, [f1], elapsed=5.0)

        # フォールバックとして chat_postMessage が呼ばれること
        mock_client.chat_postMessage.assert_called_once()

    @patch("app.notify_slack.SLACK_BOT_TOKEN", "")
    def test_raises_when_no_token(self):
        from app.notify_slack import send_notification
        meta = PaperMetadata()
        with pytest.raises(RuntimeError, match="SLACK_BOT_TOKEN"):
            send_notification("U123", meta, [], elapsed=1.0)


class TestBuildMessage:
    def test_message_contains_required_fields(self, tmp_path: Path):
        from app.notify_slack import _build_message

        f1 = tmp_path / "Smith_Nature_2024.en.md"
        f1.touch()
        meta = PaperMetadata(
            title="Amazing Paper",
            first_author="Smith",
            journal="Nature",
            year="2024",
        )
        msg = _build_message(meta, [f1], elapsed=42.3)

        assert "Amazing Paper" in msg
        assert "Smith" in msg
        assert "Nature" in msg
        assert "2024" in msg
        assert "42.3" in msg
        assert "Smith_Nature_2024.en.md" in msg
