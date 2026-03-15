"""Tests for akashic.agent.explorer — pure helpers and exploration loop."""

from __future__ import annotations

import pytest

from akashic.models import PageMeta, SiteMap
from akashic.agent.explorer import _format_site_map


# ── _format_site_map (explorer version) ──────────────────────────────────
# Note: this is a different function from spec/synthesizer._format_site_map.
# The explorer version uses "Root:" prefix and a slightly different layout.


class TestFormatSiteMapExplorer:
    def test_root_url_included(self, simple_site_map):
        result = _format_site_map(simple_site_map)
        assert "Root: https://example.com" in result

    def test_page_count_included(self, simple_site_map):
        result = _format_site_map(simple_site_map)
        assert "Total pages discovered: 2" in result

    def test_page_url_included(self, simple_site_map):
        result = _format_site_map(simple_site_map)
        assert "https://example.com/about" in result

    def test_title_included(self, simple_site_map):
        result = _format_site_map(simple_site_map)
        assert "Title: Example" in result

    def test_nav_links_included(self, simple_site_map):
        result = _format_site_map(simple_site_map)
        assert "Nav:" in result
        assert "Home" in result

    def test_headings_included(self, simple_site_map):
        result = _format_site_map(simple_site_map)
        assert "Headings:" in result
        assert "Welcome" in result

    def test_buttons_included(self, simple_site_map):
        result = _format_site_map(simple_site_map)
        assert "Buttons:" in result
        assert "Sign up" in result

    def test_text_preview_included(self, simple_site_map):
        """Pages always get a Text preview line (even if empty)."""
        result = _format_site_map(simple_site_map)
        assert "Text preview:" in result

    def test_limits_to_20_pages(self):
        pages = [PageMeta(url=f"https://example.com/page{i}") for i in range(30)]
        sm = SiteMap(root_url="https://example.com", pages=pages)
        result = _format_site_map(sm)
        assert "page19" in result
        assert "page20" not in result

    def test_empty_site_map(self):
        sm = SiteMap(root_url="https://example.com")
        result = _format_site_map(sm)
        assert "Total pages discovered: 0" in result
        assert "Root: https://example.com" in result

    def test_page_without_title_skips_title_line(self):
        sm = SiteMap(
            root_url="https://example.com",
            pages=[PageMeta(url="https://example.com", title=None)],
        )
        result = _format_site_map(sm)
        assert "Title:" not in result

    def test_page_without_nav_skips_nav_line(self):
        sm = SiteMap(
            root_url="https://example.com",
            pages=[PageMeta(url="https://example.com", nav_links=[])],
        )
        result = _format_site_map(sm)
        assert "Nav:" not in result

    def test_nav_truncated_to_10(self):
        sm = SiteMap(
            root_url="https://example.com",
            pages=[PageMeta(
                url="https://example.com",
                nav_links=[f"Link{i}" for i in range(15)],
            )],
        )
        result = _format_site_map(sm)
        assert "Link9" in result
        assert "Link10" not in result

    def test_headings_truncated_to_5(self):
        sm = SiteMap(
            root_url="https://example.com",
            pages=[PageMeta(
                url="https://example.com",
                headings=[f"Heading{i}" for i in range(10)],
            )],
        )
        result = _format_site_map(sm)
        assert "Heading4" in result
        assert "Heading5" not in result

    def test_text_preview_truncated_to_150(self):
        long_text = "A" * 300
        sm = SiteMap(
            root_url="https://example.com",
            pages=[PageMeta(url="https://example.com", text_snippet=long_text)],
        )
        result = _format_site_map(sm)
        # Only 150 chars of the text should appear
        lines = [l for l in result.split("\n") if "Text preview:" in l]
        assert len(lines) == 1
        preview_content = lines[0].split("Text preview:")[1]
        assert len(preview_content.strip()) <= 150
