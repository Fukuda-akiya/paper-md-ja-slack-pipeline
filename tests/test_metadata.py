"""メタデータ解決とファイル名正規化のテスト"""
from __future__ import annotations

from pathlib import Path
import pytest

from app.metadata import (
    sanitize_filename_component,
    generate_filename,
    extract_doi_from_url,
    extract_arxiv_id_from_url,
    PaperMetadata,
)


class TestSanitize:
    def test_ascii_passthrough(self):
        assert sanitize_filename_component("Smith") == "Smith"

    def test_spaces_to_hyphen(self):
        assert sanitize_filename_component("John Smith") == "John-Smith"

    def test_unicode_normalized(self):
        result = sanitize_filename_component("Müller")
        assert result == "Muller"

    def test_removes_special_chars(self):
        result = sanitize_filename_component("Na#ture!")
        assert result == "Nature"

    def test_empty_string(self):
        assert sanitize_filename_component("") == "unknown"

    def test_japanese_chars_normalized(self):
        # Japanese characters get transliterated or removed
        result = sanitize_filename_component("山田太郎")
        assert all(c in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-" for c in result)

    def test_consecutive_hyphens_collapsed(self):
        result = sanitize_filename_component("foo  bar")
        assert "--" not in result


class TestGenerateFilename:
    def test_basic_naming(self, tmp_path: Path):
        meta = PaperMetadata(first_author="Smith", journal="Nature", year="2024")
        path = generate_filename(meta, "en", tmp_path)
        assert path.name == "Smith_Nature_2024.en.md"

    def test_collision_avoidance(self, tmp_path: Path):
        meta = PaperMetadata(first_author="Smith", journal="Nature", year="2024")
        path1 = generate_filename(meta, "en", tmp_path)
        path1.touch()
        path2 = generate_filename(meta, "en", tmp_path)
        assert path2.name == "Smith_Nature_2024.en_v2.md"

    def test_triple_collision(self, tmp_path: Path):
        meta = PaperMetadata(first_author="Smith", journal="Nature", year="2024")
        for suffix in ["", "_v2"]:
            (tmp_path / f"Smith_Nature_2024.en{suffix}.md").touch()
        path3 = generate_filename(meta, "en", tmp_path)
        assert path3.name == "Smith_Nature_2024.en_v3.md"

    def test_missing_fields_use_defaults(self, tmp_path: Path):
        meta = PaperMetadata()
        path = generate_filename(meta, "ja", tmp_path)
        assert "unknownyear" in path.name or "unknown" in path.name
        assert path.name.endswith(".ja.md")

    def test_sanitization_applied(self, tmp_path: Path):
        meta = PaperMetadata(first_author="Ó'Brien", journal="Cell Reports", year="2023")
        path = generate_filename(meta, "bilingual", tmp_path)
        # ファイル名に使用不可文字が含まれないこと
        allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-")
        stem = path.stem  # strip .md
        assert all(c in allowed for c in path.name.replace(".md", ""))


class TestExtractors:
    def test_extract_doi_from_doi_url(self):
        url = "https://doi.org/10.1038/s41467-024-53615-5"
        doi = extract_doi_from_url(url)
        assert doi == "10.1038/s41467-024-53615-5"

    def test_extract_doi_from_bare_doi(self):
        doi = extract_doi_from_url("10.1126/science.abc1234")
        assert doi == "10.1126/science.abc1234"

    def test_no_doi_returns_none(self):
        assert extract_doi_from_url("https://arxiv.org/abs/2401.12345") is None

    def test_extract_arxiv_from_abs_url(self):
        url = "https://arxiv.org/abs/2401.12345"
        arxiv_id = extract_arxiv_id_from_url(url)
        assert arxiv_id == "2401.12345"

    def test_extract_arxiv_from_pdf_url(self):
        url = "https://arxiv.org/pdf/2401.12345v2"
        arxiv_id = extract_arxiv_id_from_url(url)
        assert arxiv_id == "2401.12345v2"

    def test_bare_arxiv_id(self):
        arxiv_id = extract_arxiv_id_from_url("2401.12345")
        assert arxiv_id == "2401.12345"

    def test_no_arxiv_returns_none(self):
        assert extract_arxiv_id_from_url("https://nature.com/paper") is None
