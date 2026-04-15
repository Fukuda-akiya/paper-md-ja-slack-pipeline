"""PDFをMarkdownに変換"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from rich.console import Console

console = Console(stderr=True)


def _convert_with_marker(pdf_path: Path, output_dir: Path) -> Path:
    """marker-pdf を使ってPDF → Markdown変換"""
    output_dir.mkdir(parents=True, exist_ok=True)
    # marker CLIは: marker_single <pdf> --output_dir <dir> --output_format markdown
    cmd = [
        sys.executable, "-m", "marker.scripts.convert_single",
        str(pdf_path),
        "--output_dir", str(output_dir),
        "--output_format", "markdown",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(
            f"marker-pdf failed:\n  stdout: {result.stdout[:500]}\n  stderr: {result.stderr[:500]}"
        )
    # markerは <output_dir>/<pdf_stem>/<pdf_stem>.md を生成
    stem = pdf_path.stem
    md_path = output_dir / stem / f"{stem}.md"
    if md_path.exists():
        return md_path
    # 代替パス探索
    for p in output_dir.rglob("*.md"):
        return p
    raise FileNotFoundError(f"marker-pdf output not found in {output_dir}")


def _convert_with_pypdf(pdf_path: Path) -> str:
    """フォールバック: pypdf でテキスト抽出 → 簡易Markdown"""
    try:
        from pypdf import PdfReader
    except ImportError:
        from PyPDF2 import PdfReader  # type: ignore

    reader = PdfReader(str(pdf_path))
    pages: list[str] = []
    for i, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        pages.append(f"<!-- page {i+1} -->\n{text}")
    return "\n\n---\n\n".join(pages)


def _convert_with_pdfplumber(pdf_path: Path) -> str:
    """フォールバック2: pdfplumber"""
    import pdfplumber  # type: ignore

    pages: list[str] = []
    with pdfplumber.open(str(pdf_path)) as pdf:
        for i, page in enumerate(pdf.pages):
            text = page.extract_text() or ""
            pages.append(f"<!-- page {i+1} -->\n{text}")
    return "\n\n---\n\n".join(pages)


def pdf_to_markdown(pdf_path: Path, tmp_dir: Path) -> tuple[str, str]:
    """
    Returns: (markdown_text, method_used)
    method_used: "marker" | "pypdf" | "pdfplumber"
    """
    # marker-pdf を試みる
    try:
        console.log("[bold blue]marker-pdf[/] で変換を試みます...")
        md_path = _convert_with_marker(pdf_path, tmp_dir / "marker_out")
        text = md_path.read_text(encoding="utf-8")
        console.log(f"[green]marker-pdf 成功[/]: {md_path}")
        return text, "marker"
    except Exception as e:
        console.log(f"[yellow]marker-pdf 失敗[/] ({e}), pypdf にフォールバック")

    # pypdf フォールバック
    try:
        text = _convert_with_pypdf(pdf_path)
        console.log("[green]pypdf 成功[/]")
        return text, "pypdf"
    except Exception as e:
        console.log(f"[yellow]pypdf 失敗[/] ({e}), pdfplumber にフォールバック")

    # pdfplumber フォールバック
    try:
        text = _convert_with_pdfplumber(pdf_path)
        console.log("[green]pdfplumber 成功[/]")
        return text, "pdfplumber"
    except Exception as e:
        raise RuntimeError(f"すべてのPDF変換手段が失敗しました: {e}") from e
