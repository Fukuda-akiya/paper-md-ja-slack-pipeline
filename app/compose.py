"""en/ja/bilingual Markdownの合成"""
from __future__ import annotations

import re

from app.notionify import count_sections, notionify
from rich.console import Console

console = Console(stderr=True)


def compose_bilingual(en_md: str, ja_md: str) -> str:
    """
    en/ja のMarkdownを段落単位で交互配置して対訳Markdownを生成する。
    見出しはjaを使い、本文は en > ja の順で並べる。
    """
    en_chunks = _split_by_heading(en_md)
    ja_chunks = _split_by_heading(ja_md)

    # チャンク数が合わない場合はzip（短い方に合わせる）
    if len(en_chunks) != len(ja_chunks):
        console.log(
            f"[yellow]bilingual: チャンク数不一致 en={len(en_chunks)} ja={len(ja_chunks)}, zip で結合[/]"
        )

    sections: list[str] = []
    for en_chunk, ja_chunk in zip(en_chunks, ja_chunks):
        en_heading, en_body = _extract_heading(en_chunk)
        ja_heading, ja_body = _extract_heading(ja_chunk)

        heading = ja_heading or en_heading
        block = ""
        if heading:
            block += heading + "\n\n"

        if en_body.strip() and ja_body.strip():
            block += f"**[EN]**\n\n{en_body.strip()}\n\n**[JA]**\n\n{ja_body.strip()}"
        elif en_body.strip():
            block += en_body.strip()
        elif ja_body.strip():
            block += ja_body.strip()

        sections.append(block)

    # 残りチャンク処理
    longer = en_chunks if len(en_chunks) > len(ja_chunks) else ja_chunks
    prefix = "[EN]" if longer is en_chunks else "[JA]"
    for chunk in longer[min(len(en_chunks), len(ja_chunks)):]:
        heading, body = _extract_heading(chunk)
        block = (heading + "\n\n" if heading else "") + f"**{prefix}**\n\n{body.strip()}"
        sections.append(block)

    return "\n\n---\n\n".join(sections)


def _split_by_heading(markdown: str) -> list[str]:
    """見出し境界でMarkdownを分割"""
    heading_re = re.compile(r"^#{1,6}\s", re.MULTILINE)
    positions = [m.start() for m in heading_re.finditer(markdown)]
    if not positions:
        return [markdown]
    chunks: list[str] = []
    for i, pos in enumerate(positions):
        end = positions[i + 1] if i + 1 < len(positions) else len(markdown)
        chunks.append(markdown[pos:end])
    # 先頭に見出し前コンテンツがあれば追加
    if positions[0] > 0:
        chunks.insert(0, markdown[: positions[0]])
    return chunks


def _extract_heading(chunk: str) -> tuple[str, str]:
    """(heading_line, body) を返す"""
    lines = chunk.split("\n", 1)
    heading_re = re.compile(r"^#{1,6}\s")
    if lines and heading_re.match(lines[0]):
        heading = lines[0]
        body = lines[1] if len(lines) > 1 else ""
        return heading, body
    return "", chunk


def apply_notionify_all(en_md: str, ja_md: str, bilingual_md: str) -> tuple[str, str, str]:
    """en/ja/bilingual すべてに notionify を適用"""
    console.log("[blue]notionify変換を適用中...[/]")

    en_n = notionify(en_md)
    ja_n = notionify(ja_md)
    bi_n = notionify(bilingual_md)

    # セクション数検証
    for label, orig, notified in [
        ("en", en_md, en_n),
        ("ja", ja_md, ja_n),
        ("bilingual", bilingual_md, bi_n),
    ]:
        orig_count = count_sections(orig)
        new_count = count_sections(notified)
        if orig_count != new_count:
            console.log(
                f"[yellow]警告: {label} セクション数が変化 {orig_count} → {new_count}[/]"
            )

    return en_n, ja_n, bi_n
