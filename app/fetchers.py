"""PDF/URLの取得"""
from __future__ import annotations

import re
import shutil
from pathlib import Path
from urllib.parse import urlparse

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from app.config import TMP_DIR


def _is_url(source: str) -> bool:
    parsed = urlparse(source)
    return parsed.scheme in ("http", "https")


def _is_doi(source: str) -> bool:
    return bool(re.match(r"^10\.\d{4,}", source))


def _arxiv_pdf_url(arxiv_id: str) -> str:
    # normalize: strip 'v\d' for PDF URL if needed
    base_id = re.sub(r"v\d+$", "", arxiv_id)
    return f"https://arxiv.org/pdf/{base_id}.pdf"


def _doi_to_url(doi: str) -> str:
    return f"https://doi.org/{doi}"


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=15))
def _download(url: str, dest: Path) -> Path:
    with httpx.stream("GET", url, timeout=60, follow_redirects=True) as resp:
        resp.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in resp.iter_bytes(chunk_size=65536):
                f.write(chunk)
    return dest


def fetch_pdf(source: str) -> Path:
    """
    source: URL / DOI / arXiv ID / ローカルパス
    Returns: tmp/ に保存したPDFのPath
    """
    # ローカルファイル
    local = Path(source)
    if local.exists() and local.suffix.lower() == ".pdf":
        dest = TMP_DIR / local.name
        shutil.copy2(local, dest)
        return dest

    url = source

    # DOI
    if _is_doi(source):
        url = _doi_to_url(source)

    # arXiv ID (例: 2401.12345)
    arxiv_m = re.match(r"^(\d{4}\.\d{4,5}(?:v\d+)?)$", source.strip())
    if arxiv_m:
        url = _arxiv_pdf_url(arxiv_m.group(1))

    # arXiv abstract URL → PDF URL
    arxiv_abs = re.search(r"arxiv\.org/abs/([0-9]{4}\.[0-9]{4,5}(?:v\d+)?)", url, re.I)
    if arxiv_abs:
        url = _arxiv_pdf_url(arxiv_abs.group(1))

    # PDF URLを確定してダウンロード
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", url[-60:]) + ".pdf"
    dest = TMP_DIR / safe_name

    if dest.exists():
        return dest  # キャッシュ利用

    return _download(url, dest)
