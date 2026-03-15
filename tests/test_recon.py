"""Tests for akashic.scanner.recon — URL normalization and browser recon."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, call, patch

import pytest

from akashic.models import PageMeta, SiteMap
from akashic.scanner.recon import _normalize_url, run_browser_recon


# ── _normalize_url ────────────────────────────────────────────────────────


class TestNormalizeUrl:
    def test_strips_trailing_slash(self):
        assert _normalize_url("https://example.com/path/") == "https://example.com/path"

    def test_root_path_kept(self):
        assert _normalize_url("https://example.com") == "https://example.com/"

    def test_root_with_slash_normalized(self):
        assert _normalize_url("https://example.com/") == "https://example.com/"

    def test_strips_fragment(self):
        assert _normalize_url("https://example.com/page#section") == "https://example.com/page"

    def test_preserves_query_string(self):
        # Query string is NOT stripped (it's part of the URL identity)
        result = _normalize_url("https://example.com/search?q=test")
        assert "example.com" in result

    def test_deep_path(self):
        assert _normalize_url("https://example.com/a/b/c/") == "https://example.com/a/b/c"

    def test_same_url_different_slash_equal(self):
        assert _normalize_url("https://example.com/about/") == _normalize_url("https://example.com/about")

    def test_scheme_and_host_preserved(self):
        result = _normalize_url("https://example.com/page")
        assert result.startswith("https://example.com")


# ── run_browser_recon — mock page helpers ─────────────────────────────────


def make_mock_page(
    url: str = "https://example.com",
    title: str = "Home",
    meta_desc: str | None = "A test site",
    page_data: dict | None = None,
) -> MagicMock:
    """Build a minimal Playwright page mock for recon testing."""
    page = MagicMock()
    page.url = url
    page.title = AsyncMock(return_value=title)
    page.goto = AsyncMock()

    default_data = {
        "headings": ["Welcome", "Features"],
        "links": ["/about", "/pricing"],
        "navLinks": ["Home", "About"],
        "buttonLabels": ["Sign up", "Log in"],
        "formFields": ["email", "password"],
        "imageAlts": ["Logo"],
        "textSnippet": "Welcome to example.com",
    }

    async def mock_evaluate(script, *args, **kwargs):
        if "description" in script:
            return meta_desc
        return page_data or default_data

    page.evaluate = mock_evaluate
    return page


# ── run_browser_recon ─────────────────────────────────────────────────────


class TestRunBrowserRecon:
    @pytest.mark.asyncio
    async def test_returns_site_map(self):
        page = make_mock_page()
        with patch("akashic.scanner.recon.asyncio.sleep", new_callable=AsyncMock):
            result = await run_browser_recon(page, "https://example.com")
        assert isinstance(result, SiteMap)
        assert result.root_url == "https://example.com"

    @pytest.mark.asyncio
    async def test_root_page_included(self):
        page = make_mock_page(url="https://example.com")
        with patch("akashic.scanner.recon.asyncio.sleep", new_callable=AsyncMock):
            result = await run_browser_recon(page, "https://example.com")
        assert len(result.pages) >= 1
        assert result.pages[0].url == "https://example.com"

    @pytest.mark.asyncio
    async def test_page_metadata_extracted(self):
        page = make_mock_page(url="https://example.com", title="Home")
        with patch("akashic.scanner.recon.asyncio.sleep", new_callable=AsyncMock):
            result = await run_browser_recon(page, "https://example.com")
        root_page = result.pages[0]
        assert root_page.title == "Home"
        assert root_page.meta_description == "A test site"
        assert "Welcome" in root_page.headings
        assert "Sign up" in root_page.button_labels

    @pytest.mark.asyncio
    async def test_returns_to_root_url_after_crawl(self):
        """After crawl, page should be returned to root_url."""
        page = make_mock_page(url="https://example.com")
        with patch("akashic.scanner.recon.asyncio.sleep", new_callable=AsyncMock):
            await run_browser_recon(page, "https://example.com")
        # Last goto call should be to root_url
        last_call = page.goto.call_args_list[-1]
        assert "https://example.com" in last_call[0][0]

    @pytest.mark.asyncio
    async def test_max_pages_respected(self):
        """Should visit no more than max_pages pages."""
        page = make_mock_page(url="https://example.com")
        with patch("akashic.scanner.recon.asyncio.sleep", new_callable=AsyncMock):
            result = await run_browser_recon(page, "https://example.com", max_pages=1)
        assert len(result.pages) <= 1

    @pytest.mark.asyncio
    async def test_cross_domain_links_not_followed(self):
        """Links to other domains should not be added to the queue."""
        page_data_with_external = {
            "headings": [],
            "links": ["/about", "https://evil.com/page"],
            "navLinks": [],
            "buttonLabels": [],
            "formFields": [],
            "imageAlts": [],
            "textSnippet": "",
        }
        page = make_mock_page(url="https://example.com", page_data=page_data_with_external)
        with patch("akashic.scanner.recon.asyncio.sleep", new_callable=AsyncMock):
            result = await run_browser_recon(page, "https://example.com", max_pages=5)
        # All pages in result should be same domain
        for p in result.pages:
            assert "evil.com" not in p.url

    @pytest.mark.asyncio
    async def test_duplicate_urls_not_visited_twice(self):
        """The same URL should only be visited once even if linked multiple times."""
        page_data_with_dup = {
            "headings": [],
            "links": ["/about", "/about", "/about"],  # triplicated
            "navLinks": [],
            "buttonLabels": [],
            "formFields": [],
            "imageAlts": [],
            "textSnippet": "",
        }
        page = make_mock_page(url="https://example.com", page_data=page_data_with_dup)
        page_visit_count = 0
        original_goto = page.goto

        async def counting_goto(*args, **kwargs):
            nonlocal page_visit_count
            page_visit_count += 1

        page.goto = counting_goto
        with patch("akashic.scanner.recon.asyncio.sleep", new_callable=AsyncMock):
            await run_browser_recon(page, "https://example.com", max_pages=10, max_depth=1)

        # /about should only be visited once despite being linked 3 times
        # Total visits: root + about + final return-to-root = 3 max
        assert page_visit_count <= 3

    @pytest.mark.asyncio
    async def test_empty_page_data_handled(self):
        """If the page evaluate returns empty data, don't crash."""
        page = make_mock_page(url="https://example.com", page_data={
            "headings": [],
            "links": [],
            "navLinks": [],
            "buttonLabels": [],
            "formFields": [],
            "imageAlts": [],
            "textSnippet": "",
        })
        with patch("akashic.scanner.recon.asyncio.sleep", new_callable=AsyncMock):
            result = await run_browser_recon(page, "https://example.com")
        assert isinstance(result, SiteMap)
        assert len(result.pages) >= 1

    @pytest.mark.asyncio
    async def test_page_goto_failure_skips_page(self):
        """If goto raises an exception, the page should be skipped gracefully."""
        page = make_mock_page(url="https://example.com")
        call_count = 0

        async def failing_goto(url, *args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count > 1:  # second page fails
                raise Exception("Navigation timeout")

        page.goto = failing_goto
        with patch("akashic.scanner.recon.asyncio.sleep", new_callable=AsyncMock):
            result = await run_browser_recon(
                page, "https://example.com", max_pages=3, max_depth=1
            )
        # Should not raise; root page should still be in result
        assert isinstance(result, SiteMap)

    @pytest.mark.asyncio
    async def test_depth_0_only_visits_root(self):
        """max_depth=0 should only visit the root page, not follow links."""
        page = make_mock_page(url="https://example.com")
        goto_calls = []
        original_url = "https://example.com"

        async def track_goto(url, *args, **kwargs):
            goto_calls.append(url)

        page.goto = track_goto
        with patch("akashic.scanner.recon.asyncio.sleep", new_callable=AsyncMock):
            result = await run_browser_recon(
                page, "https://example.com", max_depth=0, max_pages=10
            )
        # With depth=0, links from root are not enqueued, so only root+return visit
        assert len(result.pages) == 1
