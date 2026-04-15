"""著者/誌名/年の解決とファイル名生成"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential
from unidecode import unidecode


@dataclass
class PaperMetadata:
    title: str = ""
    first_author: str = ""
    journal: str = ""
    year: str = ""
    doi: str = ""
    arxiv_id: str = ""
    source: str = ""
    raw: dict = field(default_factory=dict)


def sanitize_filename_component(value: str) -> str:
    """ファイル名コンポーネントを [A-Za-z0-9._-] のみに正規化"""
    if not value:
        return "unknown"
    # Unicode正規化 → ASCII変換
    value = unicodedata.normalize("NFKD", value)
    value = unidecode(value)
    # 空白をハイフンに
    value = re.sub(r"\s+", "-", value.strip())
    # 許可文字以外を除去
    value = re.sub(r"[^A-Za-z0-9._-]", "", value)
    # 連続ハイフン・ドットを整理
    value = re.sub(r"-{2,}", "-", value)
    value = value.strip("-.")
    return value or "unknown"


def generate_filename(
    meta: PaperMetadata,
    lang: str,
    outputs_dir: Path,
) -> Path:
    """命名規則: {first_author}_{journal}_{year}.{lang}.md"""
    author = sanitize_filename_component(meta.first_author) if meta.first_author else "UnknownAuthor"
    journal = sanitize_filename_component(meta.journal) if meta.journal else "preprint"
    year = sanitize_filename_component(meta.year) if meta.year else "unknownyear"

    base = f"{author}_{journal}_{year}.{lang}.md"
    candidate = outputs_dir / base
    if not candidate.exists():
        return candidate

    # 衝突回避: _v2, _v3, ...
    stem = f"{author}_{journal}_{year}.{lang}"
    for i in range(2, 1000):
        candidate = outputs_dir / f"{stem}_v{i}.md"
        if not candidate.exists():
            return candidate
    return outputs_dir / base  # fallback


# ---- Crossref ----

@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
def _fetch_crossref(doi: str) -> dict:
    url = f"https://api.crossref.org/works/{doi}"
    resp = httpx.get(url, timeout=15, follow_redirects=True)
    resp.raise_for_status()
    return resp.json()["message"]


def resolve_from_doi(doi: str) -> PaperMetadata:
    try:
        msg = _fetch_crossref(doi)
        authors = msg.get("author", [])
        first_author = authors[0].get("family", "") if authors else ""
        container = msg.get("container-title", [])
        journal = container[0] if container else ""
        issued = msg.get("issued", {}).get("date-parts", [[]])
        year = str(issued[0][0]) if issued and issued[0] else ""
        title_list = msg.get("title", [])
        title = title_list[0] if title_list else ""
        return PaperMetadata(
            title=title,
            first_author=first_author,
            journal=journal or "preprint",
            year=year,
            doi=doi,
            raw=msg,
        )
    except Exception as exc:
        raise RuntimeError(f"Crossref lookup failed for DOI '{doi}': {exc}") from exc


# ---- arXiv ----

@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
def _fetch_arxiv(arxiv_id: str) -> dict:
    import xml.etree.ElementTree as ET

    url = f"https://export.arxiv.org/api/query?id_list={arxiv_id}&max_results=1"
    resp = httpx.get(url, timeout=15)
    resp.raise_for_status()
    root = ET.fromstring(resp.text)
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    entry = root.find("atom:entry", ns)
    if entry is None:
        raise ValueError(f"No arXiv entry found for {arxiv_id}")

    def _text(tag: str) -> str:
        el = entry.find(tag, ns)
        return el.text.strip() if el is not None and el.text else ""

    authors = entry.findall("atom:author", ns)
    first_name_el = authors[0].find("atom:name", ns) if authors else None
    first_name = first_name_el.text.strip() if first_name_el is not None and first_name_el.text else ""
    # "Firstname Lastname" → last name
    first_author_family = first_name.split()[-1] if first_name else ""

    published = _text("atom:published")  # 2024-01-01T00:00:00Z
    year = published[:4] if published else ""

    return {
        "title": _text("atom:title").replace("\n", " "),
        "first_author": first_author_family,
        "journal": "arXiv",
        "year": year,
        "arxiv_id": arxiv_id,
    }


def resolve_from_arxiv(arxiv_id: str) -> PaperMetadata:
    try:
        data = _fetch_arxiv(arxiv_id)
        return PaperMetadata(
            title=data["title"],
            first_author=data["first_author"],
            journal=data["journal"],
            year=data["year"],
            arxiv_id=arxiv_id,
            raw=data,
        )
    except Exception as exc:
        raise RuntimeError(f"arXiv lookup failed for '{arxiv_id}': {exc}") from exc


# ---- PDF ヒューリスティクス ----

def _extract_year_heuristic(text: str) -> str:
    """PDFテキスト先頭から年を推定"""
    matches = re.findall(r"\b(19[89]\d|20[012]\d)\b", text)
    if matches:
        from collections import Counter
        return Counter(matches).most_common(1)[0][0]
    return ""


def resolve_from_pdf_text(text: str, source: str = "") -> PaperMetadata:
    """PDFテキスト先頭からヒューリスティクスでメタデータ推定"""
    year = _extract_year_heuristic(text[:3000])
    # 簡易的に最初の行をタイトル候補とする
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    title = lines[0] if lines else ""
    return PaperMetadata(
        title=title,
        first_author="",
        journal="preprint",
        year=year,
        source=source,
    )


# ---- 統合解決 ----

def extract_doi_from_url(url: str) -> Optional[str]:
    m = re.search(r"10\.\d{4,}[/\\][^\s\"'<>]+", url)
    return m.group(0) if m else None


def extract_arxiv_id_from_url(url: str) -> Optional[str]:
    m = re.search(r"arxiv\.org/(?:abs|pdf)/([0-9]{4}\.[0-9]{4,5}(?:v\d+)?)", url, re.I)
    if m:
        return m.group(1)
    # bare arXiv ID
    m2 = re.match(r"^(\d{4}\.\d{4,5}(?:v\d+)?)$", url.strip())
    return m2.group(1) if m2 else None


def resolve_metadata(source: str, pdf_text: str = "") -> PaperMetadata:
    """DOI → arXiv → PDF ヒューリスティクスの優先順位でメタデータ解決"""
    doi = extract_doi_from_url(source)
    arxiv_id = extract_arxiv_id_from_url(source)

    if doi:
        try:
            meta = resolve_from_doi(doi)
            meta.source = source
            return meta
        except Exception:
            pass

    if arxiv_id:
        try:
            meta = resolve_from_arxiv(arxiv_id)
            meta.source = source
            return meta
        except Exception:
            pass

    # PDF ヒューリスティクス
    meta = resolve_from_pdf_text(pdf_text, source=source)
    return meta
