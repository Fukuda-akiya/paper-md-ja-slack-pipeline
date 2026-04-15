"""Slack通知セキュリティテスト"""
from __future__ import annotations

import json
import re
from pathlib import Path
from unittest.mock import MagicMock, call, patch

import pytest
from slack_sdk.errors import SlackApiError

from app.metadata import PaperMetadata

# ------------------------------------------------------------------ #
#  共通フィクスチャ                                                    #
# ------------------------------------------------------------------ #

ALLOWED_USER = "U11111111"
OTHER_USER   = "U99999999"
TEST_TOKEN   = "xoxb-test-1234567890"

PAPER_META = {
    "first_author": "Smith",
    "journal": "Nature",
    "year": "2024",
}


def _slack_api_error(code: str) -> SlackApiError:
    return SlackApiError(message=code, response={"ok": False, "error": code})


def _mock_client(conversations_ok: bool = True) -> MagicMock:
    client = MagicMock()
    if conversations_ok:
        client.conversations_open.return_value = {"channel": {"id": "DTEST123"}}
    else:
        client.conversations_open.side_effect = _slack_api_error("channel_not_found")
    client.files_upload_v2.return_value = {"ok": True}
    client.chat_postMessage.return_value = {"ok": True}
    return client


# ================================================================== #
#  ホワイトリスト検証                                                  #
# ================================================================== #

class TestCheckAllowedUser:
    def test_allowed_user_passes(self):
        from app.notify_slack import _check_allowed_user
        with patch("app.notify_slack.SLACK_ALLOWED_USER_IDS", [ALLOWED_USER]):
            _check_allowed_user(ALLOWED_USER)  # 例外なし

    def test_unlisted_user_raises_permission_error(self):
        from app.notify_slack import _check_allowed_user
        with patch("app.notify_slack.SLACK_ALLOWED_USER_IDS", [ALLOWED_USER]):
            with pytest.raises(PermissionError, match="送信許可リスト"):
                _check_allowed_user(OTHER_USER)

    def test_empty_whitelist_raises_value_error(self):
        from app.notify_slack import _check_allowed_user
        with patch("app.notify_slack.SLACK_ALLOWED_USER_IDS", []):
            with pytest.raises(ValueError, match="SLACK_ALLOWED_USER_IDS"):
                _check_allowed_user(ALLOWED_USER)

    def test_send_results_dm_rejects_unlisted_user(self, tmp_path: Path):
        """send_results_dm がホワイトリスト外ユーザーを拒否する"""
        from app.notify_slack import send_results_dm
        f = tmp_path / "test.en.md"
        f.write_text("# Test")
        with patch("app.notify_slack.SLACK_ALLOWED_USER_IDS", [ALLOWED_USER]):
            with pytest.raises(PermissionError):
                send_results_dm(OTHER_USER, "Title", PAPER_META, [str(f)], 1.0)

    def test_send_results_dm_rejects_when_no_whitelist(self, tmp_path: Path):
        """SLACK_ALLOWED_USER_IDS 未設定時は送信不可"""
        from app.notify_slack import send_results_dm
        f = tmp_path / "test.en.md"
        f.write_text("# Test")
        with patch("app.notify_slack.SLACK_ALLOWED_USER_IDS", []):
            with pytest.raises(ValueError):
                send_results_dm(ALLOWED_USER, "Title", PAPER_META, [str(f)], 1.0)


# ================================================================== #
#  トークン保護                                                        #
# ================================================================== #

class TestMaskToken:
    def test_masks_xoxb_token(self):
        from app.notify_slack import mask_token
        result = mask_token("xoxb-1234-5678-abcdef")
        assert "xoxb-" in result
        assert "5678" not in result
        assert "***" in result

    def test_masks_short_token(self):
        from app.notify_slack import mask_token
        result = mask_token("abc")
        assert "***" in result

    def test_empty_token(self):
        from app.notify_slack import mask_token
        assert mask_token("") == "(empty)"

    def test_token_not_in_exception_message(self, tmp_path: Path):
        """RuntimeError のメッセージにトークン生値が含まれないこと"""
        from app.notify_slack import send_results_dm
        f = tmp_path / "test.en.md"
        f.write_text("# hi")

        mock_client = MagicMock()
        mock_client.conversations_open.side_effect = _slack_api_error("channel_not_found")

        with patch("app.notify_slack.SLACK_ALLOWED_USER_IDS", [ALLOWED_USER]), \
             patch("app.notify_slack.SLACK_BOT_TOKEN", TEST_TOKEN), \
             patch("app.notify_slack._get_client", return_value=mock_client):
            with pytest.raises(RuntimeError) as exc_info:
                send_results_dm(ALLOWED_USER, "Title", PAPER_META, [str(f)], 1.0)

        assert TEST_TOKEN not in str(exc_info.value), \
            "例外メッセージにトークン生値が含まれている"

    def test_no_token_raises_runtime_error(self, tmp_path: Path):
        """SLACK_BOT_TOKEN 未設定時の明確なエラー"""
        from app.notify_slack import send_results_dm
        f = tmp_path / "test.en.md"
        f.write_text("# hi")
        with patch("app.notify_slack.SLACK_ALLOWED_USER_IDS", [ALLOWED_USER]), \
             patch("app.notify_slack.SLACK_BOT_TOKEN", ""):
            with pytest.raises(RuntimeError, match="SLACK_BOT_TOKEN"):
                send_results_dm(ALLOWED_USER, "Title", PAPER_META, [str(f)], 1.0)


# ================================================================== #
#  ファイル検証                                                        #
# ================================================================== #

class TestValidateFiles:
    def test_empty_list_raises(self):
        from app.notify_slack import _validate_files
        with pytest.raises(ValueError, match="ファイルが指定されていません"):
            _validate_files([])

    def test_nonexistent_file_raises(self):
        from app.notify_slack import _validate_files
        with pytest.raises(FileNotFoundError, match="見つかりません"):
            _validate_files(["/nonexistent/path/file.md"])

    def test_valid_file_passes(self, tmp_path: Path):
        from app.notify_slack import _validate_files
        f = tmp_path / "paper.en.md"
        f.write_text("# Test")
        result = _validate_files([str(f)])
        assert len(result) == 1
        assert result[0] == f

    def test_oversized_file_returns_empty(self, tmp_path: Path):
        """サイズ超過ファイルはテキストフォールバック用に空リストを返す"""
        from app.notify_slack import _validate_files
        f = tmp_path / "big.en.md"
        f.write_text("x" * 100)
        # 最大 0 MB に設定して強制超過
        result = _validate_files([str(f)], max_mb=0)
        assert result == []


# ================================================================== #
#  ファイルアップロード / フォールバック                               #
# ================================================================== #

class TestUploadAndFallback:
    def test_upload_success(self, tmp_path: Path):
        from app.notify_slack import _upload_files
        f = tmp_path / "paper.en.md"
        f.write_text("# Test")
        mock_client = _mock_client()

        result = _upload_files(mock_client, "DTEST123", [f], "summary")

        assert result is True
        mock_client.files_upload_v2.assert_called_once()

    def test_upload_failure_returns_false(self, tmp_path: Path):
        from app.notify_slack import _upload_files
        f = tmp_path / "paper.en.md"
        f.write_text("# Test")
        mock_client = _mock_client()
        mock_client.files_upload_v2.side_effect = _slack_api_error("not_allowed")

        result = _upload_files(mock_client, "DTEST123", [f], "summary")

        assert result is False

    def test_auth_error_propagates_immediately(self, tmp_path: Path):
        """認可エラーはリトライせず即例外"""
        from app.notify_slack import _upload_files
        f = tmp_path / "paper.en.md"
        f.write_text("# Test")
        mock_client = _mock_client()
        mock_client.files_upload_v2.side_effect = _slack_api_error("invalid_auth")

        with pytest.raises(SlackApiError):
            _upload_files(mock_client, "DTEST123", [f], "summary")

    def test_fallback_called_on_upload_failure(self, tmp_path: Path):
        """files_upload_v2 失敗 → chat.postMessage へフォールバック"""
        from app.notify_slack import send_results_dm
        f = tmp_path / "Smith_Nature_2024.en.md"
        f.write_text("# Test")

        mock_client = _mock_client()
        mock_client.files_upload_v2.side_effect = _slack_api_error("not_allowed")

        with patch("app.notify_slack.SLACK_ALLOWED_USER_IDS", [ALLOWED_USER]), \
             patch("app.notify_slack.SLACK_BOT_TOKEN", TEST_TOKEN), \
             patch("app.notify_slack._get_client", return_value=mock_client), \
             patch("app.notify_slack._AUDIT_LOG_PATH", tmp_path / "audit.log"):
            send_results_dm(ALLOWED_USER, "Title", PAPER_META, [str(f)], 5.0)

        mock_client.chat_postMessage.assert_called_once()
        call_text = mock_client.chat_postMessage.call_args[1].get("text", "")
        assert "添付に失敗" in call_text or "ローカル保存先" in call_text

    def test_fallback_message_contains_local_path(self, tmp_path: Path):
        """フォールバックメッセージにローカルパスが含まれること"""
        from app.notify_slack import send_results_dm
        f = tmp_path / "Smith_Nature_2024.en.md"
        f.write_text("# Test")

        mock_client = _mock_client()
        mock_client.files_upload_v2.side_effect = _slack_api_error("not_allowed")

        with patch("app.notify_slack.SLACK_ALLOWED_USER_IDS", [ALLOWED_USER]), \
             patch("app.notify_slack.SLACK_BOT_TOKEN", TEST_TOKEN), \
             patch("app.notify_slack._get_client", return_value=mock_client), \
             patch("app.notify_slack._AUDIT_LOG_PATH", tmp_path / "audit.log"):
            send_results_dm(ALLOWED_USER, "Title", PAPER_META, [str(f)], 5.0)

        call_text = mock_client.chat_postMessage.call_args[1].get("text", "")
        assert str(f) in call_text


# ================================================================== #
#  正常系: send_results_dm                                            #
# ================================================================== #

class TestSendResultsDm:
    def test_success_sends_files(self, tmp_path: Path):
        from app.notify_slack import send_results_dm
        files = []
        for lang in ("en", "ja", "bilingual"):
            f = tmp_path / f"Smith_Nature_2024.{lang}.md"
            f.write_text("# Test")
            files.append(str(f))

        mock_client = _mock_client()

        with patch("app.notify_slack.SLACK_ALLOWED_USER_IDS", [ALLOWED_USER]), \
             patch("app.notify_slack.SLACK_BOT_TOKEN", TEST_TOKEN), \
             patch("app.notify_slack._get_client", return_value=mock_client), \
             patch("app.notify_slack._AUDIT_LOG_PATH", tmp_path / "audit.log"):
            send_results_dm(ALLOWED_USER, "Great Paper", PAPER_META, files, 30.0)

        mock_client.conversations_open.assert_called_once_with(users=[ALLOWED_USER])
        mock_client.files_upload_v2.assert_called_once()

    def test_error_path_sends_text_only(self, tmp_path: Path):
        from app.notify_slack import send_results_dm
        mock_client = _mock_client()

        with patch("app.notify_slack.SLACK_ALLOWED_USER_IDS", [ALLOWED_USER]), \
             patch("app.notify_slack.SLACK_BOT_TOKEN", TEST_TOKEN), \
             patch("app.notify_slack._get_client", return_value=mock_client), \
             patch("app.notify_slack._AUDIT_LOG_PATH", tmp_path / "audit.log"):
            send_results_dm(
                ALLOWED_USER, "", {}, [], 1.0, error="PDF変換に失敗しました"
            )

        mock_client.chat_postMessage.assert_called_once()
        msg = mock_client.chat_postMessage.call_args[1].get("text", "")
        assert "PDF変換に失敗しました" in msg
        mock_client.files_upload_v2.assert_not_called()

    def test_missing_file_raises(self, tmp_path: Path):
        from app.notify_slack import send_results_dm
        mock_client = _mock_client()
        with patch("app.notify_slack.SLACK_ALLOWED_USER_IDS", [ALLOWED_USER]), \
             patch("app.notify_slack.SLACK_BOT_TOKEN", TEST_TOKEN), \
             patch("app.notify_slack._get_client", return_value=mock_client):
            with pytest.raises(FileNotFoundError):
                send_results_dm(
                    ALLOWED_USER, "Title", PAPER_META,
                    [str(tmp_path / "nonexistent.md")], 1.0
                )


# ================================================================== #
#  監査ログ                                                            #
# ================================================================== #

class TestAuditLog:
    def _read_last_log(self, log_path: Path) -> dict:
        lines = log_path.read_text(encoding="utf-8").strip().splitlines()
        return json.loads(lines[-1])

    def test_audit_log_written_on_success(self, tmp_path: Path):
        from app.notify_slack import send_results_dm
        f = tmp_path / "Smith_Nature_2024.en.md"
        f.write_text("# Test")
        log_path = tmp_path / "audit.log"

        mock_client = _mock_client()
        with patch("app.notify_slack.SLACK_ALLOWED_USER_IDS", [ALLOWED_USER]), \
             patch("app.notify_slack.SLACK_BOT_TOKEN", TEST_TOKEN), \
             patch("app.notify_slack._get_client", return_value=mock_client), \
             patch("app.notify_slack._AUDIT_LOG_PATH", log_path):
            send_results_dm(ALLOWED_USER, "Title", PAPER_META, [str(f)], 10.0)

        assert log_path.exists()
        record = self._read_last_log(log_path)
        assert record["slack_user"] == ALLOWED_USER
        assert record["status"] == "success"
        assert "Smith_Nature_2024.en.md" in record["sent_files"]
        assert "timestamp" in record
        assert "paper_id" in record

    def test_audit_log_written_on_fallback(self, tmp_path: Path):
        from app.notify_slack import send_results_dm
        f = tmp_path / "Smith_Nature_2024.en.md"
        f.write_text("# Test")
        log_path = tmp_path / "audit.log"

        mock_client = _mock_client()
        mock_client.files_upload_v2.side_effect = _slack_api_error("not_allowed")

        with patch("app.notify_slack.SLACK_ALLOWED_USER_IDS", [ALLOWED_USER]), \
             patch("app.notify_slack.SLACK_BOT_TOKEN", TEST_TOKEN), \
             patch("app.notify_slack._get_client", return_value=mock_client), \
             patch("app.notify_slack._AUDIT_LOG_PATH", log_path):
            send_results_dm(ALLOWED_USER, "Title", PAPER_META, [str(f)], 10.0)

        record = self._read_last_log(log_path)
        assert record["status"] == "fallback"

    def test_audit_log_no_token_value(self, tmp_path: Path):
        """監査ログにトークン生値が含まれないこと"""
        from app.notify_slack import send_results_dm
        f = tmp_path / "paper.en.md"
        f.write_text("# Test")
        log_path = tmp_path / "audit.log"

        mock_client = _mock_client()
        with patch("app.notify_slack.SLACK_ALLOWED_USER_IDS", [ALLOWED_USER]), \
             patch("app.notify_slack.SLACK_BOT_TOKEN", TEST_TOKEN), \
             patch("app.notify_slack._get_client", return_value=mock_client), \
             patch("app.notify_slack._AUDIT_LOG_PATH", log_path):
            send_results_dm(ALLOWED_USER, "Title", PAPER_META, [str(f)], 10.0)

        log_content = log_path.read_text(encoding="utf-8")
        assert TEST_TOKEN not in log_content, "監査ログにトークン生値が含まれている"

    def test_audit_log_no_paper_content(self, tmp_path: Path):
        """監査ログに論文本文が含まれないこと"""
        from app.notify_slack import send_results_dm
        secret_body = "VERY_SECRET_PAPER_CONTENT_12345"
        f = tmp_path / "paper.en.md"
        f.write_text(f"# Title\n\n{secret_body}")
        log_path = tmp_path / "audit.log"

        mock_client = _mock_client()
        with patch("app.notify_slack.SLACK_ALLOWED_USER_IDS", [ALLOWED_USER]), \
             patch("app.notify_slack.SLACK_BOT_TOKEN", TEST_TOKEN), \
             patch("app.notify_slack._get_client", return_value=mock_client), \
             patch("app.notify_slack._AUDIT_LOG_PATH", log_path):
            send_results_dm(ALLOWED_USER, "Title", PAPER_META, [str(f)], 10.0)

        log_content = log_path.read_text(encoding="utf-8")
        assert secret_body not in log_content

    def test_audit_log_is_valid_json_per_line(self, tmp_path: Path):
        """監査ログの各行が有効な JSON であること"""
        from app.notify_slack import _write_audit_log
        log_path = tmp_path / "audit.log"
        with patch("app.notify_slack._AUDIT_LOG_PATH", log_path):
            _write_audit_log(ALLOWED_USER, "Smith_Nature_2024", ["paper.en.md"], "success")
            _write_audit_log(ALLOWED_USER, "Smith_Nature_2024", ["paper.ja.md"], "fallback")

        for line in log_path.read_text(encoding="utf-8").strip().splitlines():
            record = json.loads(line)  # 例外なし = 有効 JSON
            assert "timestamp" in record
            assert "slack_user" in record
            assert "status" in record


# ================================================================== #
#  後方互換: send_notification / _build_message                       #
# ================================================================== #

class TestBackwardCompat:
    """既存 send_notification インターフェースの後方互換テスト"""

    def test_build_message_contains_required_fields(self, tmp_path: Path):
        from app.notify_slack import _build_message
        f = tmp_path / "Smith_Nature_2024.en.md"
        f.touch()
        meta = PaperMetadata(
            title="Amazing Paper",
            first_author="Smith",
            journal="Nature",
            year="2024",
        )
        msg = _build_message(meta, [f], elapsed=42.3)
        assert "Amazing Paper" in msg
        assert "Smith" in msg
        assert "Nature" in msg
        assert "2024" in msg
        assert "42.3" in msg
        assert "Smith_Nature_2024.en.md" in msg

    def test_send_notification_raises_on_empty_token(self):
        from app.notify_slack import send_notification
        meta = PaperMetadata()
        with patch("app.notify_slack.SLACK_BOT_TOKEN", ""), \
             patch("app.notify_slack.SLACK_ALLOWED_USER_IDS", [ALLOWED_USER]):
            with pytest.raises(RuntimeError, match="SLACK_BOT_TOKEN"):
                send_notification(ALLOWED_USER, meta, [], elapsed=1.0)

    def test_send_notification_rejects_unlisted_user(self):
        from app.notify_slack import send_notification
        meta = PaperMetadata(first_author="Smith", journal="Nature", year="2024")
        with patch("app.notify_slack.SLACK_ALLOWED_USER_IDS", [ALLOWED_USER]), \
             patch("app.notify_slack.SLACK_BOT_TOKEN", TEST_TOKEN):
            with pytest.raises(PermissionError):
                send_notification(OTHER_USER, meta, [], elapsed=1.0)
