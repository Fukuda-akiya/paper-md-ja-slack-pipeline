"""Notionトグル見出し変換のテスト"""
from __future__ import annotations

import pytest
from app.notionify import notionify, count_sections


SIMPLE_MD = """\
# Introduction

This is the intro text.

## Background

Background text here.

### Related Work

Related work details.

## Methods

Methods description.
"""

CODE_MD = """\
# Implementation

Here is the code:

```python
def hello():
    return "world"
```

After code block.
"""

MATH_MD = """\
# Theory

The equation is:

$$
E = mc^2
$$

And inline $x^2 + y^2 = r^2$ is also preserved.
"""

TABLE_MD = """\
# Results

| Method | Score |
|--------|-------|
| A      | 0.95  |
| B      | 0.87  |

Table caption above.
"""


class TestNotionify:
    def test_headings_become_toggle_parents(self):
        result = notionify(SIMPLE_MD)
        lines = result.split("\n")
        heading_lines = [l for l in lines if l.startswith("#")]
        assert len(heading_lines) >= 3  # # Introduction, ## Background, ## Methods 等

    def test_body_indented_under_heading(self):
        result = notionify(SIMPLE_MD)
        lines = result.split("\n")
        intro_idx = next(i for i, l in enumerate(lines) if l.startswith("# Introduction"))
        # 見出し直後の非空行がインデントされていること
        body_lines = [l for l in lines[intro_idx + 1:] if l.strip() and not l.startswith("#")]
        if body_lines:
            assert body_lines[0].startswith("  "), f"本文がインデントされていない: {repr(body_lines[0])}"

    def test_section_count_preserved(self):
        original_count = count_sections(SIMPLE_MD)
        notified = notionify(SIMPLE_MD)
        assert count_sections(notified) == original_count

    def test_code_block_preserved(self):
        result = notionify(CODE_MD)
        assert "```python" in result
        assert 'def hello():' in result
        assert 'return "world"' in result

    def test_math_block_preserved(self):
        result = notionify(MATH_MD)
        assert "$$" in result
        assert "E = mc^2" in result

    def test_inline_math_preserved(self):
        result = notionify(MATH_MD)
        assert "$x^2 + y^2 = r^2$" in result

    def test_table_preserved(self):
        result = notionify(TABLE_MD)
        assert "| Method | Score |" in result
        assert "| A      | 0.95  |" in result

    def test_nested_headings_hierarchy(self):
        result = notionify(SIMPLE_MD)
        lines = result.split("\n")
        # ## Background は # Introduction の子として配置
        intro_idx = next((i for i, l in enumerate(lines) if l.startswith("# Introduction")), -1)
        bg_idx = next((i for i, l in enumerate(lines) if l.strip().startswith("## Background")), -1)
        assert intro_idx < bg_idx, "# Introduction が ## Background より前にあること"

    def test_empty_section_body_not_lost(self):
        md = "# Title\n\nSome content here.\n\n# Another\n\nMore content.\n"
        result = notionify(md)
        assert "Some content here." in result
        assert "More content." in result

    def test_graceful_fallback_on_error(self):
        # 通常のMarkdownでは変換失敗しないが、
        # count_sections は原文と一致するべき
        md = "# A\n\nText\n\n## B\n\nMore\n"
        result = notionify(md)
        assert count_sections(result) == count_sections(md)

    def test_no_content_loss(self):
        result = notionify(SIMPLE_MD)
        # 主要キーワードがすべて保持されていること
        for keyword in ["Introduction", "Background", "Related Work", "Methods"]:
            assert keyword in result, f"'{keyword}' が消失した"
