"""bilingual合成のテスト"""
from __future__ import annotations

import pytest
from app.compose import compose_bilingual, _split_by_heading, _extract_heading


EN_MD = """\
# Introduction

This is the introduction.

## Background

Background text in English.
"""

JA_MD = """\
# はじめに

これはイントロダクションです。

## 背景

日本語の背景説明。
"""


class TestSplitByHeading:
    def test_splits_correctly(self):
        chunks = _split_by_heading(EN_MD)
        assert len(chunks) >= 2

    def test_no_heading_returns_whole(self):
        text = "Just plain text\nwithout headings\n"
        chunks = _split_by_heading(text)
        assert len(chunks) == 1
        assert text in chunks[0]


class TestExtractHeading:
    def test_heading_extracted(self):
        chunk = "# Introduction\n\nBody text here."
        heading, body = _extract_heading(chunk)
        assert heading == "# Introduction"
        assert "Body text here." in body

    def test_no_heading(self):
        chunk = "Plain text without heading."
        heading, body = _extract_heading(chunk)
        assert heading == ""
        assert "Plain text" in body


class TestComposeBilingual:
    def test_both_languages_present(self):
        result = compose_bilingual(EN_MD, JA_MD)
        assert "[EN]" in result
        assert "[JA]" in result

    def test_english_content_preserved(self):
        result = compose_bilingual(EN_MD, JA_MD)
        assert "introduction" in result.lower() or "Introduction" in result

    def test_japanese_content_preserved(self):
        result = compose_bilingual(EN_MD, JA_MD)
        assert "はじめに" in result or "イントロ" in result

    def test_section_separator_present(self):
        result = compose_bilingual(EN_MD, JA_MD)
        assert "---" in result

    def test_unequal_chunks_handled(self):
        en = "# A\n\nText A.\n\n# B\n\nText B.\n"
        ja = "# A-ja\n\nText A ja.\n"
        # zip動作でエラーなく完了すること
        result = compose_bilingual(en, ja)
        assert result  # 空でないこと
