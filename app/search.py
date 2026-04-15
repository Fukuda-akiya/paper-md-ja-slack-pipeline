"""自然言語クエリによる論文検索（将来拡張）"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential
from rich.console import Console

console = Console(stderr=True)


@dataclass
class SearchResult:
    title: str
    url: str
    doi: Optional[str] = None
    arxiv_id: Optional[str] = None
    authors: list[str] = None
    year: Optional[str] = None
    abstract: Optional[str] = None

    def __post_init__(self):
        if self.authors is None:
            self.authors = []


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
def search_crossref(query: str, max_results: int = 5) -> list[SearchResult]:
    """Crossref APIで論文検索"""
    url = "https://api.crossref.org/works"
    params = {
        "query": query,
        "rows": max_results,
        "select": "DOI,title,author,published,container-title,URL",
    }
    resp = httpx.get(url, params=params, timeout=20)
    resp.raise_for_status()
    items = resp.json().get("message", {}).get("items", [])

    results: list[SearchResult] = []
    for item in items:
        titles = item.get("title", [""])
        title = titles[0] if titles else ""
        doi = item.get("DOI", "")
        authors = [
            a.get("family", "") for a in item.get("author", []) if a.get("family")
        ]
        issued = item.get("published", {}).get("date-parts", [[]])
        year = str(issued[0][0]) if issued and issued[0] else None
        results.append(
            SearchResult(
                title=title,
                url=f"https://doi.org/{doi}" if doi else item.get("URL", ""),
                doi=doi or None,
                authors=authors,
                year=year,
            )
        )
    return results


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
def search_arxiv(query: str, max_results: int = 5) -> list[SearchResult]:
    """arXiv APIで論文検索"""
    import xml.etree.ElementTree as ET

    url = "https://export.arxiv.org/api/query"
    params = {
        "search_query": f"all:{query}",
        "max_results": max_results,
        "sortBy": "relevance",
    }
    resp = httpx.get(url, params=params, timeout=20)
    resp.raise_for_status()

    root = ET.fromstring(resp.text)
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    results: list[SearchResult] = []

    for entry in root.findall("atom:entry", ns):
        def _text(tag: str) -> str:
            el = entry.find(tag, ns)
            return el.text.strip() if el is not None and el.text else ""

        title = _text("atom:title").replace("\n", " ")
        arxiv_url = _text("atom:id")  # https://arxiv.org/abs/XXXX.XXXXX

        authors_els = entry.findall("atom:author", ns)
        authors = []
        for a in authors_els:
            n = a.find("atom:name", ns)
            if n is not None and n.text:
                authors.append(n.text.strip().split()[-1])  # family name

        published = _text("atom:published")
        year = published[:4] if published else None
        abstract = _text("atom:summary").replace("\n", " ")

        # arXiv ID を抽出
        import re
        m = re.search(r"(\d{4}\.\d{4,5}(?:v\d+)?)", arxiv_url)
        arxiv_id = m.group(1) if m else None

        results.append(
            SearchResult(
                title=title,
                url=arxiv_url,
                arxiv_id=arxiv_id,
                authors=authors,
                year=year,
                abstract=abstract,
            )
        )
    return results


def search_papers(query: str, max_results: int = 3) -> list[SearchResult]:
    """
    自然言語クエリで論文を検索。
    arXiv + Crossref の結果を統合して返す。
    """
    results: list[SearchResult] = []
    try:
        results += search_arxiv(query, max_results=max_results)
        console.log(f"[blue]arXiv[/]: {len(results)}件")
    except Exception as e:
        console.log(f"[yellow]arXiv 検索失敗[/]: {e}")

    try:
        crossref = search_crossref(query, max_results=max_results)
        results += crossref
        console.log(f"[blue]Crossref[/]: {len(crossref)}件")
    except Exception as e:
        console.log(f"[yellow]Crossref 検索失敗[/]: {e}")

    return results[:max_results]


def pick_best(results: list[SearchResult]) -> Optional[SearchResult]:
    """最上位の検索結果を返す（将来: LLMで選定）"""
    return results[0] if results else None
