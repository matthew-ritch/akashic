"""Tests for akashic.agent.tools — BrowserTools pure logic and shell/curl safety."""

from __future__ import annotations

import asyncio
import io
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from akashic.agent.tools import BrowserTools, _base_domain


# ── Helpers ──────────────────────────────────────────────────────────────


def make_mock_page(
    url: str = "https://example.com",
    title: str = "Test Page",
    body_text: str = "Hello world",
) -> MagicMock:
    """Return a minimal Playwright Page mock."""
    page = MagicMock()
    page.url = url
    page.title = AsyncMock(return_value=title)
    page.inner_text = AsyncMock(return_value=body_text)
    page.goto = AsyncMock()
    page.wait_for_timeout = AsyncMock()
    page.wait_for_load_state = AsyncMock()
    page.evaluate = AsyncMock(return_value={})
    page.screenshot = AsyncMock(return_value=b"\x89PNG\r\n\x1a\n" + b"\x00" * 100)
    page.context = MagicMock()
    page.keyboard = MagicMock()
    page.keyboard.press = AsyncMock()
    page.keyboard.type = AsyncMock()
    page.mouse = MagicMock()
    page.mouse.wheel = AsyncMock()
    page.mouse.click = AsyncMock()
    page.get_by_role = MagicMock(return_value=MagicMock(count=AsyncMock(return_value=0)))
    page.get_by_text = MagicMock(return_value=MagicMock(count=AsyncMock(return_value=0)))
    page.get_by_placeholder = MagicMock(return_value=MagicMock(count=AsyncMock(return_value=0)))
    page.get_by_label = MagicMock(return_value=MagicMock(count=AsyncMock(return_value=0)))
    page.locator = MagicMock(return_value=MagicMock(count=AsyncMock(return_value=0)))
    return page


def make_tools(
    tmp_path: Path,
    url: str = "https://example.com",
    allowed: set[str] | None = None,
) -> BrowserTools:
    page = make_mock_page(url=url)
    return BrowserTools(
        page,
        tmp_path / "screenshots",
        allowed_domains=allowed or {"example.com"},
    )


# ── _base_domain ─────────────────────────────────────────────────────────


class TestBaseDomain:
    def test_strips_www(self):
        assert _base_domain("www.example.com") == "example.com"

    def test_leaves_plain_domain(self):
        assert _base_domain("example.com") == "example.com"

    def test_lowercase(self):
        assert _base_domain("EXAMPLE.COM") == "example.com"

    def test_subdomain_not_stripped(self):
        assert _base_domain("app.example.com") == "app.example.com"

    def test_www_subdomain_only(self):
        assert _base_domain("www.app.example.com") == "app.example.com"

    def test_localhost(self):
        assert _base_domain("localhost") == "localhost"


# ── BrowserTools._is_allowed_domain ──────────────────────────────────────


class TestIsAllowedDomain:
    def test_exact_match(self, tmp_path):
        tools = make_tools(tmp_path, allowed={"example.com"})
        assert tools._is_allowed_domain("example.com") is True

    def test_www_stripped_for_comparison(self, tmp_path):
        tools = make_tools(tmp_path, allowed={"example.com"})
        assert tools._is_allowed_domain("www.example.com") is True

    def test_subdomain_allowed(self, tmp_path):
        tools = make_tools(tmp_path, allowed={"example.com"})
        assert tools._is_allowed_domain("app.example.com") is True

    def test_different_domain_blocked(self, tmp_path):
        tools = make_tools(tmp_path, allowed={"example.com"})
        assert tools._is_allowed_domain("evil.com") is False

    def test_partial_match_not_allowed(self, tmp_path):
        tools = make_tools(tmp_path, allowed={"example.com"})
        assert tools._is_allowed_domain("notexample.com") is False

    def test_multiple_allowed_domains(self, tmp_path):
        tools = make_tools(tmp_path, allowed={"example.com", "cdn.net"})
        assert tools._is_allowed_domain("cdn.net") is True
        assert tools._is_allowed_domain("example.com") is True
        assert tools._is_allowed_domain("other.com") is False


# ── BrowserTools._dom_diff ────────────────────────────────────────────────


class TestDomDiff:
    def test_identical_returns_empty(self, tmp_path):
        tools = make_tools(tmp_path)
        assert tools._dom_diff("hello", "hello") == ""

    def test_both_empty_returns_empty(self, tmp_path):
        tools = make_tools(tmp_path)
        assert tools._dom_diff("", "") == ""

    def test_addition_shown(self, tmp_path):
        tools = make_tools(tmp_path)
        diff = tools._dom_diff("line one", "line one\nnew line added")
        assert "DOM diff:" in diff
        assert "+new line added" in diff

    def test_removal_shown(self, tmp_path):
        tools = make_tools(tmp_path)
        diff = tools._dom_diff("old line\nkeep this", "keep this")
        assert "DOM diff:" in diff
        assert "-old line" in diff

    def test_truncation_at_max_lines(self, tmp_path):
        tools = make_tools(tmp_path)
        before = "\n".join(f"line {i}" for i in range(100))
        after = "\n".join(f"modified {i}" for i in range(100))
        diff = tools._dom_diff(before, after, max_lines=10)
        assert "truncated at 10 lines" in diff

    def test_no_truncation_under_limit(self, tmp_path):
        tools = make_tools(tmp_path)
        diff = tools._dom_diff("a\nb", "a\nc")
        assert "truncated" not in diff

    def test_from_empty_to_content(self, tmp_path):
        tools = make_tools(tmp_path)
        diff = tools._dom_diff("", "brand new content")
        assert "brand new content" in diff


# ── BrowserTools TOOL_DEFINITIONS ────────────────────────────────────────


class TestToolDefinitions:
    def test_all_required_tools_present(self):
        names = {t["name"] for t in BrowserTools.TOOL_DEFINITIONS}
        expected = {
            "navigate", "click", "click_at", "type_text", "keyboard_type",
            "extract_text", "list_elements", "scroll", "screenshot",
            "press_key", "done", "curl", "shell",
        }
        assert names == expected

    def test_each_tool_has_name_and_schema(self):
        for tool in BrowserTools.TOOL_DEFINITIONS:
            assert "name" in tool
            assert "description" in tool
            assert "input_schema" in tool
            assert tool["input_schema"]["type"] == "object"

    def test_required_fields_defined(self):
        req_map = {t["name"]: t["input_schema"].get("required", []) for t in BrowserTools.TOOL_DEFINITIONS}
        assert "url" in req_map["navigate"]
        assert "text" in req_map["click"]
        assert "x" in req_map["click_at"]
        assert "y" in req_map["click_at"]
        assert "field" in req_map["type_text"]
        assert "key" in req_map["press_key"]
        assert "summary" in req_map["done"]
        assert "command" in req_map["shell"]
        assert "input" in req_map["shell"]


# ── BrowserTools.execute — unknown tool ───────────────────────────────────


class TestExecuteDispatch:
    @pytest.mark.asyncio
    async def test_unknown_tool_returns_error(self, tmp_path):
        tools = make_tools(tmp_path)
        result = await tools.execute("nonexistent_tool", {})
        assert result["type"] == "text"
        assert "Unknown tool" in result["text"]

    @pytest.mark.asyncio
    async def test_known_tool_dispatched(self, tmp_path):
        tools = make_tools(tmp_path)
        # scroll is simple and doesn't need a real page
        result = await tools.execute("scroll", {"direction": "down"})
        assert result["type"] == "text"
        assert "Scrolled" in result["text"]


# ── BrowserTools._navigate domain enforcement ─────────────────────────────


class TestNavigateDomain:
    @pytest.mark.asyncio
    async def test_allowed_domain_navigates(self, tmp_path):
        tools = make_tools(tmp_path, allowed={"example.com"})
        tools._page.inner_text = AsyncMock(return_value="page content")
        tools._page.evaluate = AsyncMock(return_value=[])
        result = await tools._navigate({"url": "https://example.com/page"})
        assert result["type"] == "text"
        tools._page.goto.assert_called_once()

    @pytest.mark.asyncio
    async def test_blocked_domain_returns_error(self, tmp_path):
        tools = make_tools(tmp_path, allowed={"example.com"})
        result = await tools._navigate({"url": "https://evil.com"})
        assert result["type"] == "text"
        assert "Cannot navigate outside" in result["text"]
        tools._page.goto.assert_not_called()

    @pytest.mark.asyncio
    async def test_subdomain_of_allowed_domain_navigates(self, tmp_path):
        tools = make_tools(tmp_path, allowed={"example.com"})
        tools._page.inner_text = AsyncMock(return_value="page content")
        tools._page.evaluate = AsyncMock(return_value=[])
        result = await tools._navigate({"url": "https://app.example.com/page"})
        assert "Cannot navigate" not in result.get("text", "")


# ── BrowserTools._scroll ──────────────────────────────────────────────────


class TestScroll:
    @pytest.mark.asyncio
    async def test_scroll_down(self, tmp_path):
        tools = make_tools(tmp_path)
        result = await tools._scroll({"direction": "down"})
        assert "Scrolled down" in result["text"]
        tools._page.mouse.wheel.assert_called_once_with(0, 500)

    @pytest.mark.asyncio
    async def test_scroll_up(self, tmp_path):
        tools = make_tools(tmp_path)
        result = await tools._scroll({"direction": "up"})
        assert "Scrolled up" in result["text"]
        tools._page.mouse.wheel.assert_called_once_with(0, -500)


# ── BrowserTools._press_key validation ────────────────────────────────────


class TestPressKey:
    @pytest.mark.asyncio
    async def test_escape_allowed(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.inner_text = AsyncMock(return_value="")
        tools._page.evaluate = AsyncMock(return_value=[])
        result = await tools._press_key({"key": "Escape"})
        assert result["type"] == "text"
        assert "not allowed" not in result["text"]

    @pytest.mark.asyncio
    async def test_enter_allowed(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.inner_text = AsyncMock(return_value="")
        tools._page.evaluate = AsyncMock(return_value=[])
        result = await tools._press_key({"key": "Enter"})
        assert "not allowed" not in result["text"]

    @pytest.mark.asyncio
    async def test_modifier_combo_allowed(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.inner_text = AsyncMock(return_value="")
        tools._page.evaluate = AsyncMock(return_value=[])
        result = await tools._press_key({"key": "Meta+k"})
        assert "not allowed" not in result["text"]

    @pytest.mark.asyncio
    async def test_control_a_allowed(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.inner_text = AsyncMock(return_value="")
        tools._page.evaluate = AsyncMock(return_value=[])
        result = await tools._press_key({"key": "Control+a"})
        assert "not allowed" not in result["text"]

    @pytest.mark.asyncio
    async def test_arbitrary_key_blocked(self, tmp_path):
        tools = make_tools(tmp_path)
        result = await tools._press_key({"key": "F12"})
        assert "not allowed" in result["text"]

    @pytest.mark.asyncio
    async def test_multi_char_key_blocked(self, tmp_path):
        # Multi-char non-whitelisted key (e.g. "PrintScreen") should be blocked
        tools = make_tools(tmp_path)
        result = await tools._press_key({"key": "PrintScreen"})
        assert "not allowed" in result["text"]


# ── BrowserTools._done screenshot diversity ───────────────────────────────


class TestDone:
    @pytest.mark.asyncio
    async def test_done_blocked_with_fewer_than_3_unique_pages(self, tmp_path):
        tools = make_tools(tmp_path)
        # Only 2 unique page paths
        tools._screenshot_urls = [
            "https://example.com/",
            "https://example.com/about",
        ]
        result = await tools._done({"summary": "done"})
        assert "Cannot finish yet" in result["text"]
        assert "3" in result["text"]

    @pytest.mark.asyncio
    async def test_done_allowed_with_3_unique_pages(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._screenshot_urls = [
            "https://example.com/",
            "https://example.com/about",
            "https://example.com/pricing",
        ]
        result = await tools._done({"summary": "All done"})
        assert result["type"] == "text"
        assert "Cannot finish" not in result["text"]
        assert "All done" in result["text"]

    @pytest.mark.asyncio
    async def test_done_blocked_same_url_multiple_times(self, tmp_path):
        tools = make_tools(tmp_path)
        # 3 screenshots but all same page
        tools._screenshot_urls = [
            "https://example.com/",
            "https://example.com/",
            "https://example.com/",
        ]
        result = await tools._done({"summary": "done"})
        assert "Cannot finish yet" in result["text"]

    @pytest.mark.asyncio
    async def test_done_with_zero_screenshots_blocked(self, tmp_path):
        tools = make_tools(tmp_path)
        result = await tools._done({"summary": "done"})
        assert "Cannot finish yet" in result["text"]


# ── BrowserTools._curl domain enforcement ────────────────────────────────


class TestCurl:
    @pytest.mark.asyncio
    async def test_blocked_domain_returns_error(self, tmp_path):
        tools = make_tools(tmp_path, allowed={"example.com"})
        result = await tools._curl({"url": "https://evil.com/api"})
        assert "Cannot fetch outside" in result["text"]

    @pytest.mark.asyncio
    async def test_allowed_domain_fetches(self, tmp_path):
        tools = make_tools(tmp_path, allowed={"example.com"})
        import httpx
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = '{"ok": true}'
        tools._http_client = MagicMock()
        tools._http_client.get = AsyncMock(return_value=mock_response)
        result = await tools._curl({"url": "https://example.com/api/data"})
        assert result["type"] == "text"
        assert "200" in result["text"]
        assert '{"ok": true}' in result["text"]

    @pytest.mark.asyncio
    async def test_response_truncated_at_20k(self, tmp_path):
        tools = make_tools(tmp_path, allowed={"example.com"})
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "x" * 25000
        tools._http_client = MagicMock()
        tools._http_client.get = AsyncMock(return_value=mock_response)
        result = await tools._curl({"url": "https://example.com/big"})
        assert "truncated" in result["text"]
        assert len(result["text"]) < 25000 + 200  # some slack for the prefix

    @pytest.mark.asyncio
    async def test_network_error_returns_message(self, tmp_path):
        tools = make_tools(tmp_path, allowed={"example.com"})
        tools._http_client = MagicMock()
        tools._http_client.get = AsyncMock(side_effect=Exception("Connection refused"))
        result = await tools._curl({"url": "https://example.com/down"})
        assert "curl failed" in result["text"]


# ── BrowserTools._shell allowlist ─────────────────────────────────────────


class TestShell:
    @pytest.mark.asyncio
    async def test_grep_allowed(self, tmp_path):
        tools = make_tools(tmp_path)
        result = await tools._shell({"command": "grep hello", "input": "hello world\ngoodbye"})
        assert result["type"] == "text"
        assert "hello world" in result["text"]

    @pytest.mark.asyncio
    async def test_wc_allowed(self, tmp_path):
        tools = make_tools(tmp_path)
        # wc -l counts newline characters; trailing \n gives 3
        result = await tools._shell({"command": "wc -l", "input": "line1\nline2\nline3\n"})
        assert result["type"] == "text"
        assert "3" in result["text"]

    @pytest.mark.asyncio
    async def test_head_allowed(self, tmp_path):
        tools = make_tools(tmp_path)
        result = await tools._shell({"command": "head -1", "input": "first\nsecond\nthird"})
        assert "first" in result["text"]
        assert "second" not in result["text"]

    @pytest.mark.asyncio
    async def test_pipe_allowed(self, tmp_path):
        tools = make_tools(tmp_path)
        result = await tools._shell({"command": "grep foo | wc -l", "input": "foo\nbar\nfoo\nbaz"})
        assert "2" in result["text"]

    @pytest.mark.asyncio
    async def test_rm_blocked(self, tmp_path):
        tools = make_tools(tmp_path)
        result = await tools._shell({"command": "rm -rf /", "input": ""})
        assert result["type"] == "text"
        assert "not allowed" in result["text"]
        assert "rm" in result["text"]

    @pytest.mark.asyncio
    async def test_cat_blocked(self, tmp_path):
        tools = make_tools(tmp_path)
        result = await tools._shell({"command": "cat /etc/passwd", "input": ""})
        assert "not allowed" in result["text"]

    @pytest.mark.asyncio
    async def test_python_blocked(self, tmp_path):
        tools = make_tools(tmp_path)
        result = await tools._shell({"command": "python -c 'import os; os.system(\"ls\")'", "input": ""})
        assert "not allowed" in result["text"]

    @pytest.mark.asyncio
    async def test_bash_blocked(self, tmp_path):
        tools = make_tools(tmp_path)
        result = await tools._shell({"command": "bash -c ls", "input": ""})
        assert "not allowed" in result["text"]

    @pytest.mark.asyncio
    async def test_pipe_with_blocked_command_fails(self, tmp_path):
        tools = make_tools(tmp_path)
        result = await tools._shell({"command": "grep foo | cat", "input": "foo"})
        assert "not allowed" in result["text"]

    @pytest.mark.asyncio
    async def test_sed_allowed(self, tmp_path):
        tools = make_tools(tmp_path)
        result = await tools._shell({"command": "sed 's/foo/bar/g'", "input": "foo baz foo"})
        assert "bar baz bar" in result["text"]

    @pytest.mark.asyncio
    async def test_output_truncated_at_8k(self, tmp_path):
        tools = make_tools(tmp_path)
        big_input = "x\n" * 10000
        result = await tools._shell({"command": "grep x", "input": big_input})
        assert "truncated" in result["text"]

    @pytest.mark.asyncio
    async def test_empty_command_segment_returns_error(self, tmp_path):
        tools = make_tools(tmp_path)
        result = await tools._shell({"command": "grep foo |", "input": "foo"})
        # Empty segment after pipe
        assert result["type"] == "text"

    @pytest.mark.asyncio
    async def test_sort_allowed(self, tmp_path):
        tools = make_tools(tmp_path)
        result = await tools._shell({"command": "sort", "input": "banana\napple\ncherry"})
        assert "apple" in result["text"]

    @pytest.mark.asyncio
    async def test_jq_allowed(self, tmp_path):
        tools = make_tools(tmp_path)
        result = await tools._shell({"command": "jq '.name'", "input": '{"name": "Alice"}'})
        assert "Alice" in result["text"]


# ── screenshot_count and screenshot_data properties ──────────────────────


class TestScreenshotProperties:
    def test_initial_count_is_zero(self, tmp_path):
        tools = make_tools(tmp_path)
        assert tools.screenshot_count == 0

    def test_screenshot_data_initially_empty(self, tmp_path):
        tools = make_tools(tmp_path)
        assert tools.screenshot_data == []


# ── BrowserTools._extract_text ────────────────────────────────────────────


class TestExtractText:
    @pytest.mark.asyncio
    async def test_basic_output(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.inner_text = AsyncMock(return_value="Hello world")
        tools._page.title = AsyncMock(return_value="My Page")
        tools._page.url = "https://example.com"
        result = await tools._extract_text({})
        assert result["type"] == "text"
        assert "Hello world" in result["text"]
        assert "URL: https://example.com" in result["text"]
        assert "Title: My Page" in result["text"]

    @pytest.mark.asyncio
    async def test_truncates_at_4000_chars(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.inner_text = AsyncMock(return_value="x" * 5000)
        tools._page.title = AsyncMock(return_value="Page")
        result = await tools._extract_text({})
        assert "truncated" in result["text"]

    @pytest.mark.asyncio
    async def test_short_text_not_truncated(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.inner_text = AsyncMock(return_value="short text")
        tools._page.title = AsyncMock(return_value="Page")
        result = await tools._extract_text({})
        assert "truncated" not in result["text"]

    @pytest.mark.asyncio
    async def test_updates_last_page_text(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.inner_text = AsyncMock(return_value="current content")
        tools._page.title = AsyncMock(return_value="Page")
        await tools._extract_text({})
        assert tools._last_page_text == "current content"


# ── BrowserTools._list_elements ───────────────────────────────────────────


class TestListElements:
    @pytest.mark.asyncio
    async def test_link_formatted(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.evaluate = AsyncMock(return_value=[
            {"type": "link", "text": "Home", "href": "https://example.com/"},
        ])
        result = await tools._list_elements({})
        assert "[link] Home → https://example.com/" in result["text"]

    @pytest.mark.asyncio
    async def test_button_formatted(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.evaluate = AsyncMock(return_value=[
            {"type": "button", "text": "Sign up"},
        ])
        result = await tools._list_elements({})
        assert "[button] Sign up" in result["text"]

    @pytest.mark.asyncio
    async def test_input_formatted(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.evaluate = AsyncMock(return_value=[
            {"type": "input", "label": "email"},
        ])
        result = await tools._list_elements({})
        assert "[input] email" in result["text"]

    @pytest.mark.asyncio
    async def test_editor_with_text_preview(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.evaluate = AsyncMock(return_value=[
            {"type": "editor", "label": "Notes", "text": "Draft content"},
        ])
        result = await tools._list_elements({})
        assert "[editor] Notes" in result["text"]
        assert '"Draft content"' in result["text"]

    @pytest.mark.asyncio
    async def test_editor_without_text_no_preview(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.evaluate = AsyncMock(return_value=[
            {"type": "editor", "label": "Notes", "text": ""},
        ])
        result = await tools._list_elements({})
        assert "[editor] Notes" in result["text"]
        assert '""' not in result["text"]

    @pytest.mark.asyncio
    async def test_no_elements_message(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.evaluate = AsyncMock(return_value=[])
        result = await tools._list_elements({})
        assert "No interactive elements found" in result["text"]

    @pytest.mark.asyncio
    async def test_link_without_href(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.evaluate = AsyncMock(return_value=[
            {"type": "link", "text": "Click me", "href": ""},
        ])
        result = await tools._list_elements({})
        assert "[link] Click me" in result["text"]
        assert "→" not in result["text"]

    @pytest.mark.asyncio
    async def test_includes_page_url_in_header(self, tmp_path):
        tools = make_tools(tmp_path, url="https://example.com/page")
        tools._page.evaluate = AsyncMock(return_value=[
            {"type": "button", "text": "OK"},
        ])
        result = await tools._list_elements({})
        assert "https://example.com/page" in result["text"]


# ── BrowserTools._click_at ────────────────────────────────────────────────


class TestClickAt:
    @pytest.mark.asyncio
    async def test_basic_click(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.inner_text = AsyncMock(return_value="page content after click")
        tools._page.evaluate = AsyncMock(return_value=[])
        result = await tools._click_at({"x": 100, "y": 200})
        assert result["type"] == "text"
        assert "Clicked at (100, 200)" in result["text"]
        tools._page.mouse.click.assert_called_once_with(100, 200)

    @pytest.mark.asyncio
    async def test_includes_current_url(self, tmp_path):
        tools = make_tools(tmp_path, url="https://example.com/after")
        tools._page.inner_text = AsyncMock(return_value="content")
        tools._page.evaluate = AsyncMock(return_value=[])
        result = await tools._click_at({"x": 50, "y": 50})
        assert "https://example.com/after" in result["text"]

    @pytest.mark.asyncio
    async def test_dom_diff_shown_when_changed(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._last_page_text = "before click"
        tools._page.inner_text = AsyncMock(side_effect=["before click", "after click\nnew content appeared"])
        tools._page.evaluate = AsyncMock(return_value=[])
        result = await tools._click_at({"x": 10, "y": 10})
        assert "DOM diff:" in result["text"]

    @pytest.mark.asyncio
    async def test_updates_last_page_text(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.inner_text = AsyncMock(return_value="updated page text")
        tools._page.evaluate = AsyncMock(return_value=[])
        await tools._click_at({"x": 10, "y": 10})
        assert tools._last_page_text == "updated page text"


# ── BrowserTools._type_text ───────────────────────────────────────────────


class TestTypeText:
    def _make_locator(self, count=1):
        loc = MagicMock()
        loc.count = AsyncMock(return_value=count)
        loc.first = MagicMock()
        loc.first.fill = AsyncMock()
        return loc

    @pytest.mark.asyncio
    async def test_types_by_placeholder(self, tmp_path):
        tools = make_tools(tmp_path)
        loc = self._make_locator(count=1)
        tools._page.get_by_placeholder = MagicMock(return_value=loc)
        tools._page.inner_text = AsyncMock(return_value="")
        tools._page.evaluate = AsyncMock(return_value=[])
        result = await tools._type_text({"field": "email", "text": "user@example.com"})
        assert "Typed into email" in result["text"]
        loc.first.fill.assert_called_once_with("user@example.com")

    @pytest.mark.asyncio
    async def test_falls_back_to_label(self, tmp_path):
        tools = make_tools(tmp_path)
        empty_loc = self._make_locator(count=0)
        label_loc = self._make_locator(count=1)
        tools._page.get_by_placeholder = MagicMock(return_value=empty_loc)
        tools._page.get_by_label = MagicMock(return_value=label_loc)
        tools._page.inner_text = AsyncMock(return_value="")
        tools._page.evaluate = AsyncMock(return_value=[])
        await tools._type_text({"field": "Email Address", "text": "x@y.com"})
        label_loc.first.fill.assert_called_once_with("x@y.com")

    @pytest.mark.asyncio
    async def test_field_not_found_returns_error(self, tmp_path):
        tools = make_tools(tmp_path)
        empty = self._make_locator(count=0)
        tools._page.get_by_placeholder = MagicMock(return_value=empty)
        tools._page.get_by_label = MagicMock(return_value=empty)
        tools._page.locator = MagicMock(return_value=empty)
        result = await tools._type_text({"field": "nonexistent", "text": "hello"})
        assert "No input found" in result["text"]
        assert "keyboard_type" in result["text"]  # helpful hint

    @pytest.mark.asyncio
    async def test_fill_exception_returns_error(self, tmp_path):
        tools = make_tools(tmp_path)
        loc = self._make_locator(count=1)
        loc.first.fill = AsyncMock(side_effect=Exception("Element not interactable"))
        tools._page.get_by_placeholder = MagicMock(return_value=loc)
        result = await tools._type_text({"field": "email", "text": "x"})
        assert "Type failed" in result["text"]


# ── BrowserTools._keyboard_type ───────────────────────────────────────────


class TestKeyboardType:
    @pytest.mark.asyncio
    async def test_types_text(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.inner_text = AsyncMock(return_value="")
        tools._page.evaluate = AsyncMock(return_value=[])
        result = await tools._keyboard_type({"text": "Hello world"})
        assert "Typed via keyboard" in result["text"]
        tools._page.keyboard.type.assert_called_once_with("Hello world", delay=30)

    @pytest.mark.asyncio
    async def test_submit_true_presses_enter(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.inner_text = AsyncMock(return_value="")
        tools._page.evaluate = AsyncMock(return_value=[])
        await tools._keyboard_type({"text": "query", "submit": True})
        tools._page.keyboard.press.assert_called_once_with("Enter")

    @pytest.mark.asyncio
    async def test_submit_false_no_enter(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.inner_text = AsyncMock(return_value="")
        tools._page.evaluate = AsyncMock(return_value=[])
        await tools._keyboard_type({"text": "query", "submit": False})
        tools._page.keyboard.press.assert_not_called()

    @pytest.mark.asyncio
    async def test_submit_default_no_enter(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.inner_text = AsyncMock(return_value="")
        tools._page.evaluate = AsyncMock(return_value=[])
        await tools._keyboard_type({"text": "query"})  # no submit key
        tools._page.keyboard.press.assert_not_called()

    @pytest.mark.asyncio
    async def test_exception_returns_error(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.keyboard.type = AsyncMock(side_effect=Exception("Keyboard error"))
        result = await tools._keyboard_type({"text": "hello"})
        assert "keyboard_type failed" in result["text"]


# ── BrowserTools._screenshot ──────────────────────────────────────────────


class TestScreenshotCapture:
    @pytest.mark.asyncio
    async def test_returns_image_result(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._screenshots_dir.mkdir(parents=True, exist_ok=True)
        mock_img = MagicMock()
        mock_img.size = (800, 600)
        with patch("akashic.agent.tools.Image") as mock_pil:
            mock_pil.open.return_value = mock_img
            result = await tools._screenshot({})
        assert result["type"] == "image"
        assert result["source"]["type"] == "base64"
        assert result["source"]["media_type"] == "image/png"
        assert "data" in result["source"]
        assert "path" in result
        assert "url" in result

    @pytest.mark.asyncio
    async def test_increments_counter(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._screenshots_dir.mkdir(parents=True, exist_ok=True)
        mock_img = MagicMock()
        mock_img.size = (800, 600)
        with patch("akashic.agent.tools.Image") as mock_pil:
            mock_pil.open.return_value = mock_img
            await tools._screenshot({})
            await tools._screenshot({})
        assert tools.screenshot_count == 2

    @pytest.mark.asyncio
    async def test_tracks_screenshot_url(self, tmp_path):
        tools = make_tools(tmp_path, url="https://example.com/page")
        tools._screenshots_dir.mkdir(parents=True, exist_ok=True)
        mock_img = MagicMock()
        mock_img.size = (800, 600)
        with patch("akashic.agent.tools.Image") as mock_pil:
            mock_pil.open.return_value = mock_img
            await tools._screenshot({})
        assert "https://example.com/page" in tools._screenshot_urls

    @pytest.mark.asyncio
    async def test_capped_at_5_in_data(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._screenshots_dir.mkdir(parents=True, exist_ok=True)
        mock_img = MagicMock()
        mock_img.size = (800, 600)
        with patch("akashic.agent.tools.Image") as mock_pil:
            mock_pil.open.return_value = mock_img
            for _ in range(7):
                await tools._screenshot({})
        assert len(tools.screenshot_data) == 5

    @pytest.mark.asyncio
    async def test_large_image_resized(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._screenshots_dir.mkdir(parents=True, exist_ok=True)
        mock_img = MagicMock()
        mock_img.size = (3000, 2000)  # larger than _MAX_SCREENSHOT_DIM (1568)
        resized_img = MagicMock()

        def fake_save(buf, format):
            buf.write(b"resized_data")

        resized_img.save = fake_save
        mock_img.resize.return_value = resized_img
        with patch("akashic.agent.tools.Image") as mock_pil:
            mock_pil.open.return_value = mock_img
            mock_pil.LANCZOS = 1
            await tools._screenshot({})
        mock_img.resize.assert_called_once()

    @pytest.mark.asyncio
    async def test_small_image_not_resized(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._screenshots_dir.mkdir(parents=True, exist_ok=True)
        mock_img = MagicMock()
        mock_img.size = (1280, 900)  # within limit
        with patch("akashic.agent.tools.Image") as mock_pil:
            mock_pil.open.return_value = mock_img
            await tools._screenshot({})
        mock_img.resize.assert_not_called()


# ── BrowserTools._safe_page_name ──────────────────────────────────────────


class TestSafePageName:
    @pytest.mark.asyncio
    async def test_uses_title(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.title = AsyncMock(return_value="My Dashboard")
        name = await tools._safe_page_name()
        assert "My_Dashboard" in name

    @pytest.mark.asyncio
    async def test_special_chars_replaced(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.title = AsyncMock(return_value="Page: Title & More!")
        name = await tools._safe_page_name()
        assert ":" not in name
        assert "&" not in name
        assert "!" not in name

    @pytest.mark.asyncio
    async def test_truncated_at_40_chars(self, tmp_path):
        tools = make_tools(tmp_path)
        tools._page.title = AsyncMock(return_value="A" * 100)
        name = await tools._safe_page_name()
        assert len(name) <= 40

    @pytest.mark.asyncio
    async def test_empty_title_falls_back_to_url_slug(self, tmp_path):
        tools = make_tools(tmp_path, url="https://example.com/dashboard")
        tools._page.title = AsyncMock(return_value="")
        name = await tools._safe_page_name()
        assert "dashboard" in name

    @pytest.mark.asyncio
    async def test_empty_title_and_root_url_defaults_to_page(self, tmp_path):
        tools = make_tools(tmp_path, url="https://example.com/")
        tools._page.title = AsyncMock(return_value="")
        name = await tools._safe_page_name()
        # url.split("/")[-1] is "" for root, so falls back to "page"
        assert name == "page"
