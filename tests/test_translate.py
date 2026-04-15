"""Markdownチャンク分割のテスト"""
from __future__ import annotations

import pytest
from app.translate import split_into_chunks


SAMPLE_MD = """\
# Introduction

This is the introduction paragraph. It contains some text about the topic.

## Background

Background section with more details.

### Related Work

Related work subsection.

## Methods

Methods section.

# Results

Results section.
"""


class TestSplitIntoChunks:
    def test_splits_at_headings(self):
        chunks = split_into_chunks(SAMPLE_MD, max_chars=10000)
        # 各チャンクが見出しで始まる（最初のチャンクを除く）
        heading_chunks = [c for c in chunks if c.strip().startswith("#")]
        assert len(heading_chunks) >= 2

    def test_no_empty_chunks(self):
        chunks = split_into_chunks(SAMPLE_MD, max_chars=10000)
        for chunk in chunks:
            assert chunk.strip() != ""

    def test_small_max_chars_forces_split(self):
        long_text = "# Section\n\n" + "word " * 500
        chunks = split_into_chunks(long_text, max_chars=200)
        assert len(chunks) > 1

    def test_preserves_code_blocks(self):
        md = "# Code\n\n```python\nx = 1\ny = 2\n```\n\nAfter code.\n"
        chunks = split_into_chunks(md, max_chars=10000)
        full = "\n\n".join(chunks)
        assert "```python" in full
        assert "x = 1" in full

    def test_math_blocks_preserved(self):
        md = "# Math\n\n$$\nE = mc^2\n$$\n\nText after.\n"
        chunks = split_into_chunks(md, max_chars=10000)
        full = "\n\n".join(chunks)
        assert "$$" in full
        assert "E = mc^2" in full

    def test_single_section_stays_together(self):
        md = "# Only Section\n\nThis is the only content.\n"
        chunks = split_into_chunks(md, max_chars=10000)
        assert len(chunks) == 1

    def test_total_content_preserved(self):
        chunks = split_into_chunks(SAMPLE_MD, max_chars=100)
        joined = "\n".join(chunks)
        # 主要なキーワードが保持されていること
        assert "Introduction" in joined
        assert "Background" in joined
        assert "Methods" in joined
        assert "Results" in joined
