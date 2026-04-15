"""Notion向けトグル付き見出し形式への変換"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from rich.console import Console

console = Console(stderr=True)


@dataclass
class HeadingBlock:
    level: int
    title: str
    children: list[str] = field(default_factory=list)
    sub_blocks: list["HeadingBlock"] = field(default_factory=list)


# 見出し行を検出する正規表現
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$")

# 保護が必要なブロックのパターン
FENCE_RE = re.compile(r"^```")
MATH_BLOCK_RE = re.compile(r"^\$\$")
TABLE_RE = re.compile(r"^\|")


def _is_protected_start(line: str) -> bool:
    return bool(FENCE_RE.match(line) or MATH_BLOCK_RE.match(line))


def _indent_block(text: str, indent: str = "  ") -> str:
    """各行をインデント（空行は保持）"""
    lines = text.split("\n")
    return "\n".join(indent + l if l.strip() else "" for l in lines)


def notionify(markdown: str) -> str:
    """
    Markdownの見出しをNotionトグル見出し形式に変換する。

    変換仕様:
    - 各見出しをトグル親として扱い、配下本文を2スペースインデント
    - 階層構造を維持 (h2配下のh3はh2の子ブロック内でさらにトグル)
    - コードブロック・数式ブロック・表の構造を保持
    - 変換失敗時は原文を返しつつ警告ログ
    """
    try:
        return _do_notionify(markdown)
    except Exception as e:
        console.log(f"[yellow]警告: notionify変換失敗 ({e}), 原文Markdownを維持します[/]")
        return markdown


def _do_notionify(markdown: str) -> str:
    lines = markdown.split("\n")
    result: list[str] = []
    i = 0
    in_fence = False
    fence_char = ""
    in_math_block = False

    while i < len(lines):
        line = lines[i]

        # コードフェンス管理
        fence_match = re.match(r"^(`{3,}|~{3,})", line)
        if fence_match and not in_math_block:
            if not in_fence:
                in_fence = True
                fence_char = fence_match.group(1)[0]
            elif line.strip().startswith(fence_char):
                in_fence = False
                fence_char = ""
            result.append(line)
            i += 1
            continue

        # 数式ブロック管理
        if MATH_BLOCK_RE.match(line) and not in_fence:
            if not in_math_block:
                in_math_block = True
            else:
                in_math_block = False
            result.append(line)
            i += 1
            continue

        # フェンス/数式ブロック内はそのまま出力
        if in_fence or in_math_block:
            result.append(line)
            i += 1
            continue

        # 見出し行の処理
        heading_match = HEADING_RE.match(line)
        if heading_match:
            level = len(heading_match.group(1))

            # 見出し行はそのまま出力（トグル親）
            result.append(line)

            # 直属の本文行（次の見出しが出るまでの非見出し行）をインデント
            # 子見出し自体はインデントしない（階層を維持）
            body_lines: list[str] = []
            j = i + 1
            sub_fence = False
            sub_fence_char = ""
            sub_math = False

            while j < len(lines):
                next_line = lines[j]

                # サブフェンス管理
                sub_fence_m = re.match(r"^(`{3,}|~{3,})", next_line)
                if sub_fence_m and not sub_math:
                    if not sub_fence:
                        sub_fence = True
                        sub_fence_char = sub_fence_m.group(1)[0]
                    elif next_line.strip().startswith(sub_fence_char):
                        sub_fence = False
                        sub_fence_char = ""
                    body_lines.append(next_line)
                    j += 1
                    continue

                if MATH_BLOCK_RE.match(next_line) and not sub_fence:
                    sub_math = not sub_math
                    body_lines.append(next_line)
                    j += 1
                    continue

                if sub_fence or sub_math:
                    body_lines.append(next_line)
                    j += 1
                    continue

                # 任意の見出しが来たら本文収集を停止（見出し自体は次ループで処理）
                if HEADING_RE.match(next_line):
                    break

                body_lines.append(next_line)
                j += 1

            if body_lines:
                for bl in body_lines:
                    if bl.strip():
                        result.append("  " + bl)
                    else:
                        result.append("")

            i = j
            continue

        result.append(line)
        i += 1

    return "\n".join(result)


def count_sections(markdown: str) -> int:
    """見出しセクション数を数える（検証用）"""
    return sum(1 for line in markdown.splitlines() if HEADING_RE.match(line))
