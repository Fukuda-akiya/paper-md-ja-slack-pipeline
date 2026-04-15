"""Markdownの日本語翻訳（Anthropic / Gemini バックエンド切り替え対応）"""
from __future__ import annotations

import re

from tenacity import retry, stop_after_attempt, wait_exponential
from rich.console import Console

from app.config import (
    ANTHROPIC_API_KEY,
    ANTHROPIC_MODEL,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    MAX_CHARS_PER_CHUNK,
    TRANSLATION_BACKEND,
)

console = Console(stderr=True)

SYSTEM_PROMPT = """\
あなたは学術論文の翻訳専門家です。以下のルールを厳守して英語の学術論文Markdownを日本語に翻訳してください。

## 翻訳ルール
1. Markdown構造（見出しレベル、箇条書き、表、コードブロック）を完全に保持する
2. 数式（$...$, $$...$$）は一切改変しない
3. 引用キー ([1], [Smith2024], \\cite{...} など) は改変しない
4. 専門用語は初出で「日本語（英語）」と併記し、以降は日本語優先
5. 不明瞭な箇所には [訳注: ...] を付ける
6. HTML コメント (<!-- ... -->) はそのまま保持
7. コードブロック (```...```) 内は翻訳しない
8. URLやDOIはそのまま保持
9. 翻訳文のみ出力し、説明や前置きは一切付けない
"""


# ------------------------------------------------------------------ #
#  チャンク分割                                                        #
# ------------------------------------------------------------------ #

def split_into_chunks(markdown: str, max_chars: int = MAX_CHARS_PER_CHUNK) -> list[str]:
    """見出し境界でMarkdownをチャンク分割。超過分は段落境界で再分割。"""
    heading_pattern = re.compile(r"^(#{1,6}\s.+)$", re.MULTILINE)
    parts: list[str] = []
    last = 0
    for m in heading_pattern.finditer(markdown):
        if m.start() > last:
            parts.append(markdown[last:m.start()])
        last = m.start()
    parts.append(markdown[last:])

    chunks: list[str] = []
    for part in parts:
        if len(part) <= max_chars:
            if part.strip():
                chunks.append(part)
        else:
            paragraphs = re.split(r"\n{2,}", part)
            current = ""
            for para in paragraphs:
                if len(current) + len(para) + 2 > max_chars and current:
                    chunks.append(current)
                    current = para
                else:
                    current = current + "\n\n" + para if current else para
            if current.strip():
                chunks.append(current)

    return [c for c in chunks if c.strip()]


# ------------------------------------------------------------------ #
#  Anthropic バックエンド                                             #
# ------------------------------------------------------------------ #

@retry(stop=stop_after_attempt(4), wait=wait_exponential(multiplier=2, min=3, max=30))
def _translate_chunk_anthropic(client, chunk: str) -> str:
    import anthropic
    message = client.messages.create(
        model=ANTHROPIC_MODEL,
        max_tokens=8192,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": f"以下のMarkdownを日本語に翻訳してください:\n\n{chunk}"}],
    )
    return message.content[0].text


def _translate_all_anthropic(chunks: list[str]) -> list[str]:
    if not ANTHROPIC_API_KEY:
        raise RuntimeError(
            "ANTHROPIC_API_KEY が設定されていません。"
            " .env を確認するか TRANSLATION_BACKEND=gemini を設定してください。"
        )
    import anthropic
    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    results = []
    for i, chunk in enumerate(chunks, 1):
        console.log(f"  [Anthropic] チャンク {i}/{len(chunks)} ({len(chunk)} chars)...")
        try:
            results.append(_translate_chunk_anthropic(client, chunk))
        except Exception as e:
            console.log(f"  [red]チャンク {i} 失敗[/]: {e}")
            results.append(f"<!-- 翻訳失敗: {e} -->\n{chunk}")
    return results


# ------------------------------------------------------------------ #
#  Gemini バックエンド                                                #
# ------------------------------------------------------------------ #

@retry(stop=stop_after_attempt(4), wait=wait_exponential(multiplier=2, min=3, max=30))
def _translate_chunk_gemini(client, chunk: str) -> str:
    prompt = f"{SYSTEM_PROMPT}\n\n以下のMarkdownを日本語に翻訳してください:\n\n{chunk}"
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
    )
    return response.text


def _translate_all_gemini(chunks: list[str]) -> list[str]:
    if not GEMINI_API_KEY:
        raise RuntimeError(
            "GEMINI_API_KEY が設定されていません。"
            " Google AI Studio (aistudio.google.com) で無料キーを取得して .env に設定してください。"
        )
    from google import genai
    client = genai.Client(api_key=GEMINI_API_KEY)
    results = []
    for i, chunk in enumerate(chunks, 1):
        console.log(f"  [Gemini] チャンク {i}/{len(chunks)} ({len(chunk)} chars)...")
        try:
            results.append(_translate_chunk_gemini(client, chunk))
        except Exception as e:
            console.log(f"  [red]チャンク {i} 失敗[/]: {e}")
            results.append(f"<!-- 翻訳失敗: {e} -->\n{chunk}")
    return results


# ------------------------------------------------------------------ #
#  公開インターフェース                                               #
# ------------------------------------------------------------------ #

def translate_markdown(markdown: str) -> str:
    """Markdown全体を翻訳して返す。バックエンドは TRANSLATION_BACKEND で切り替え。"""
    chunks = split_into_chunks(markdown)
    total = len(chunks)
    console.log(f"[blue]翻訳開始[/] (backend={TRANSLATION_BACKEND}, {total} チャンク)")

    if TRANSLATION_BACKEND == "gemini":
        translated_parts = _translate_all_gemini(chunks)
    elif TRANSLATION_BACKEND == "anthropic":
        translated_parts = _translate_all_anthropic(chunks)
    else:
        raise RuntimeError(
            f"不明な TRANSLATION_BACKEND: '{TRANSLATION_BACKEND}'"
            " ('anthropic' または 'gemini' を指定してください)"
        )

    return "\n\n".join(translated_parts)
