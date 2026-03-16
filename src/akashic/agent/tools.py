"""Browser tools for the exploration agent."""

from __future__ import annotations

import asyncio
import base64
import difflib
import io
import shlex
from pathlib import Path

import json
import logging

import httpx
from PIL import Image
from playwright.async_api import Page

logger = logging.getLogger("akashic.tools")

# Anthropic hard limit is 8000px per dimension; target well below that for faster API calls
_MAX_SCREENSHOT_DIM = 1568


def _base_domain(hostname: str) -> str:
    """Strip 'www.' and return the base domain for comparison."""
    return hostname.lower().removeprefix("www.")


class BrowserTools:
    """Wraps a Playwright page and provides tool functions for the LLM agent."""

    def __init__(self, page: Page, screenshots_dir: Path, allowed_domains: set[str], debug: bool = False):
        self._page = page
        self._screenshots_dir = screenshots_dir
        self._allowed_domains = {_base_domain(d) for d in allowed_domains}
        self._screenshot_count = 0
        self._debug = debug
        self._last_page_text: str = ""  # for DOM diffing
        self._last_page_url: str = ""   # for context deduplication
        self._click_failures: dict[str, int] = {}  # text -> consecutive failure count
        self._screenshot_urls: list[str] = []  # URLs where screenshots were taken
        self._screenshot_data: list[dict] = []  # base64 screenshots for synthesis
        self._http_client = httpx.AsyncClient(
            follow_redirects=True,
            timeout=15.0,
            headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"},
        )

    # ── Tool definitions (for Claude tool_use) ──

    TOOL_DEFINITIONS = [
        {
            "name": "navigate",
            "description": "Navigate to a URL. Returns the page title and current URL.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "The URL to navigate to"},
                },
                "required": ["url"],
            },
        },
        {
            "name": "click",
            "description": (
                "Click an element on the page by its text content or description. "
                "If multiple elements match, you'll see a numbered list — retry with "
                "the 'index' parameter (1-based) to pick which one."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "text": {
                        "type": "string",
                        "description": "The visible text of the element to click",
                    },
                    "index": {
                        "type": "integer",
                        "description": "1-based index to pick when multiple elements match (from the numbered list in the ambiguity error)",
                    },
                },
                "required": ["text"],
            },
        },
        {
            "name": "click_at",
            "description": (
                "Click at a specific pixel coordinate on the page. Use after taking a "
                "screenshot when you can identify the target visually but not by text. "
                "Coordinates are relative to the top-left of the viewport."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "x": {"type": "integer", "description": "Horizontal pixel coordinate"},
                    "y": {"type": "integer", "description": "Vertical pixel coordinate"},
                },
                "required": ["x", "y"],
            },
        },
        {
            "name": "type_text",
            "description": (
                "Type text into a standard form input/textarea identified by its "
                "placeholder, label, or name. For rich-text editors or contenteditable "
                "areas (shown as [editor] in list_elements), click the element first "
                "then use keyboard_type instead."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "field": {
                        "type": "string",
                        "description": "The placeholder, label, or name of the input field",
                    },
                    "text": {
                        "type": "string",
                        "description": "The text to type",
                    },
                },
                "required": ["field", "text"],
            },
        },
        {
            "name": "keyboard_type",
            "description": (
                "Type text via the keyboard into whatever element currently has focus. "
                "Use this after clicking on a rich-text editor, contenteditable area, "
                "or any non-standard input. Click the target element first to focus it."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "text": {
                        "type": "string",
                        "description": "The text to type",
                    },
                    "submit": {
                        "type": "boolean",
                        "description": "Press Enter after typing (default: false)",
                    },
                },
                "required": ["text"],
            },
        },
        {
            "name": "extract_text",
            "description": (
                "Get all visible text content on the current page. "
                "Use this as your primary way to understand page content. "
                "Automatically detects and highlights any visible modals, dialogs, "
                "or overlays at the top of the output."
            ),
            "input_schema": {
                "type": "object",
                "properties": {},
            },
        },
        {
            "name": "list_elements",
            "description": (
                "List all interactive elements on the current page: links, buttons, "
                "forms, inputs. Returns their text and type. If a modal or overlay "
                "is open, its elements are listed first with [MODAL] prefix."
            ),
            "input_schema": {
                "type": "object",
                "properties": {},
            },
        },
        {
            "name": "scroll",
            "description": "Scroll the page up or down.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "direction": {
                        "type": "string",
                        "enum": ["up", "down"],
                        "description": "Direction to scroll",
                    },
                },
                "required": ["direction"],
            },
        },
        {
            "name": "screenshot",
            "description": (
                "Take a screenshot of the current page. Use this when you need visual "
                "information: layout, colors, visual hierarchy, charts, images. "
                "Do NOT use for every page — most pages you can understand from text."
            ),
            "input_schema": {
                "type": "object",
                "properties": {},
            },
        },
        {
            "name": "press_key",
            "description": (
                "Press a keyboard key or key combination. Use 'Escape' to close "
                "modals/dropdowns, 'Enter' to submit forms, 'Tab' to move focus. "
                "Supports modifier combos like 'Meta+k', 'Control+a', 'Shift+Enter'."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "key": {
                        "type": "string",
                        "description": (
                            "Key name or combo. Single keys: Escape, Enter, Tab, Space, "
                            "ArrowDown, ArrowUp, Backspace. "
                            "Combos: Meta+k, Control+a, Shift+Enter, Alt+Tab"
                        ),
                    },
                },
                "required": ["key"],
            },
        },
        {
            "name": "done",
            "description": "Signal that you have finished exploring and have enough observations to document the product reality.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "summary": {
                        "type": "string",
                        "description": "Brief summary of your overall observations",
                    },
                },
                "required": ["summary"],
            },
        },

        {
            "name": "curl",
            "description": (
                "Fetch a URL via HTTP GET and return the response body as text. "
                "Useful for fetching raw HTML, JSON APIs, or other resources. "
                "Stays within the target domain. Pair with shell() to grep/filter the output."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "The URL to fetch"},
                },
                "required": ["url"],
            },
        },
        {
            "name": "shell",
            "description": (
                "Run a shell pipeline (grep, sed, awk, wc, head, tail, sort, uniq, cut, tr, jq) "
                "on provided text input. Use this to filter, count, or transform large text "
                "from extract_text or curl results. The 'input' text is piped to stdin."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": (
                            "Shell command to run. Only grep, sed, awk, wc, head, tail, "
                            "sort, uniq, cut, tr, and jq are allowed. "
                            "Pipes between allowed commands are fine. "
                            "Example: 'grep -i price | wc -l'"
                        ),
                    },
                    "input": {
                        "type": "string",
                        "description": "Text to pipe into the command as stdin",
                    },
                },
                "required": ["command", "input"],
            },
        },
    ]

    # ── Tool implementations ──

    async def execute(self, tool_name: str, tool_input: dict) -> dict:
        """Execute a tool and return the result."""
        if self._debug:
            input_summary = json.dumps(tool_input, ensure_ascii=False)[:500]
            logger.debug("TOOL CALL: %s(%s)", tool_name, input_summary)

        handler = {
            "navigate": self._navigate,
            "click": self._click,
            "click_at": self._click_at,
            "type_text": self._type_text,
            "keyboard_type": self._keyboard_type,
            "extract_text": self._extract_text,
            "list_elements": self._list_elements,
            "scroll": self._scroll,
            "screenshot": self._screenshot,
            "press_key": self._press_key,
            "done": self._done,

            "curl": self._curl,
            "shell": self._shell,
        }.get(tool_name)

        if handler is None:
            return {"type": "text", "text": f"Unknown tool: {tool_name}"}

        result = await handler(tool_input)

        if self._debug:
            if result.get("type") == "image":
                logger.debug("TOOL RESULT: %s → [image %s]", tool_name, result.get("path", "?"))
            else:
                text = result.get("text", "")
                logger.debug("TOOL RESULT: %s →\n%s", tool_name, text)

        return result

    def _is_allowed_domain(self, hostname: str) -> bool:
        """Check if a hostname is within the allowed domain set."""
        base = _base_domain(hostname)
        # Allow exact match or subdomain match (e.g. app.notion.so matches notion.so)
        return any(
            base == allowed or base.endswith("." + allowed)
            for allowed in self._allowed_domains
        )

    async def _navigate(self, inp: dict) -> dict:
        url = inp["url"]
        from urllib.parse import urlparse
        parsed = urlparse(url)
        if parsed.hostname and not self._is_allowed_domain(parsed.hostname):
            return {"type": "text", "text": f"Cannot navigate outside {', '.join(sorted(self._allowed_domains))}"}

        try:
            await self._page.goto(url, wait_until="domcontentloaded", timeout=15000)
        except Exception:
            await self._page.goto(url, wait_until="commit", timeout=15000)

        # Track any new domain we landed on after redirect
        landed_host = urlparse(self._page.url).hostname
        if landed_host:
            self._allowed_domains.add(_base_domain(landed_host))

        # Brief settle time for JS frameworks to render
        await self._page.wait_for_timeout(500)
        text_after = await self._page.inner_text("body")
        diff = self._dom_diff(self._last_page_text, text_after)
        self._last_page_text = text_after
        self._last_page_url = self._page.url
        result = f"Navigated to: {self._page.url}\nTitle: {await self._page.title()}"
        if diff:
            result += f"\n\n{diff}"
        result += "\n\n" + await self._get_page_context(include_full_text=True)
        return {"type": "text", "text": result}

    async def _dismiss_blocking_overlay(self) -> bool:
        """Try to dismiss any blocking overlay/modal/tooltip via Escape.

        Returns True if something was dismissed.
        """
        try:
            dismissed = await self._page.evaluate("""() => {
                const selectors = [
                    '[role="dialog"]', '[role="alertdialog"]', '[role="tooltip"]',
                    '[data-overlay]', '.modal', '.popup', '.popover',
                    '[aria-modal="true"]',
                ];
                for (const sel of selectors) {
                    const el = document.querySelector(sel);
                    if (el && el.offsetParent !== null) return true;
                }
                return false;
            }""")
            if dismissed:
                await self._page.keyboard.press("Escape")
                await self._page.wait_for_timeout(400)
                return True
        except Exception:
            pass
        return False

    async def _click(self, inp: dict) -> dict:
        text = inp["text"]
        pick_index = inp.get("index")  # 1-based index for disambiguation

        # 2-strike rule: if we've failed on this exact text twice, block further attempts
        failure_count = self._click_failures.get(text, 0)
        if failure_count >= 2:
            self._click_failures.pop(text, None)  # reset for future
            el_result = await self._list_elements({})
            return {
                "type": "text",
                "text": (
                    f"BLOCKED: 2 consecutive failures clicking '{text}'. "
                    f"Use navigate() with a URL from the interactive elements list instead.\n\n"
                    f"{el_result.get('text', '')}"
                ),
            }

        async def _resolve_locator(text: str, pick_index: int | None = None):
            """Find a unique locator or raise with details about ambiguity."""
            locator = self._page.get_by_role("link", name=text)
            if await locator.count() == 0:
                locator = self._page.get_by_role("button", name=text)
            if await locator.count() == 0:
                locator = self._page.get_by_text(text, exact=False)

            count = await locator.count()
            if count == 0:
                return None, f"No element found with text: '{text}'. Check the interactive elements list for exact text."
            if count > 1:
                # If the agent specified an index, use it to disambiguate
                if pick_index is not None:
                    idx = pick_index - 1  # convert to 0-based
                    if 0 <= idx < count:
                        return locator.nth(idx), None
                    return None, f"Index {pick_index} out of range (1-{count})."

                # Gather the visible text and href of each match to help the agent pick
                previews = []
                for i in range(min(count, 5)):
                    try:
                        el = locator.nth(i)
                        el_text = await el.inner_text(timeout=2000)
                        el_text = el_text.strip().replace("\n", " ")[:80]
                        href = await el.get_attribute("href", timeout=1000) or ""
                        if href:
                            previews.append(f"  {i+1}. \"{el_text}\" → {href}")
                        else:
                            previews.append(f"  {i+1}. \"{el_text}\"")
                    except Exception:
                        previews.append(f"  {i+1}. (could not read text)")
                msg = (
                    f"Ambiguous: '{text}' matched {count} elements. "
                    f"Retry with index parameter to pick one:\n" + "\n".join(previews)
                )
                return None, msg
            return locator, None

        try:
            locator, err = await _resolve_locator(text, pick_index)
            if err:
                self._click_failures[text] = failure_count + 1
                return {"type": "text", "text": err}

            url_before = self._page.url

            # Watch for a popup/new tab before clicking
            async with self._page.context.expect_page(timeout=3000) as new_page_info:
                await locator.first.click(timeout=5000)
                await self._page.wait_for_load_state("domcontentloaded", timeout=8000)
            # A new tab opened — switch to it
            new_page = await new_page_info.value
            await new_page.wait_for_load_state("domcontentloaded", timeout=10000)
            # Remap our page reference to the new tab
            self._page = new_page
            text_after = await self._page.inner_text("body")
            diff = self._dom_diff(self._last_page_text, text_after)
            self._last_page_text = text_after
            self._last_page_url = self._page.url
            context = await self._get_page_context(include_full_text=True)
            parts = [
                f"Clicked: {text} (opened new tab)",
                f"Now at: {self._page.url}\nTitle: {await self._page.title()}",
            ]
            if diff:
                parts.append(diff)
            parts.append(context)
            self._click_failures.pop(text, None)  # success — reset
            return {"type": "text", "text": "\n\n".join(parts)}
        except Exception:
            # No new tab — normal same-tab navigation
            pass

        try:
            locator, err = await _resolve_locator(text, pick_index)
            if err:
                self._click_failures[text] = failure_count + 1
                return {"type": "text", "text": err}

            # Snapshot state before click
            url_before = self._page.url

            await locator.first.click(timeout=5000)

            # Wait for the page to settle — try networkidle first (catches
            # SPA data fetches), fall back to a shorter timeout.
            try:
                await self._page.wait_for_load_state("networkidle", timeout=5000)
            except Exception:
                pass
            # Extra buffer for JS frameworks to finish rendering
            await self._page.wait_for_timeout(800)

            url_after = self._page.url
            text_after = await self._page.inner_text("body")
            diff = self._dom_diff(self._last_page_text, text_after)
            self._last_page_text = text_after

            if url_after != url_before:
                note = ""
            elif diff:
                note = " (page content changed)"
            else:
                note = " (no visible change)"
        except Exception as e:
            # Click timed out — try dismissing a blocking overlay and retry once
            if "Timeout" in str(e):
                dismissed = await self._dismiss_blocking_overlay()
                if dismissed:
                    try:
                        locator, err = await _resolve_locator(text, pick_index)
                        if not err and locator:
                            await locator.first.click(timeout=5000)
                            await self._page.wait_for_timeout(800)
                            text_after = await self._page.inner_text("body")
                            diff = self._dom_diff(self._last_page_text, text_after)
                            self._last_page_text = text_after
                            self._click_failures.pop(text, None)
                            url_changed = self._page.url != self._last_page_url
                            self._last_page_url = self._page.url
                            context = await self._get_page_context(include_full_text=url_changed)
                            parts = [
                                f"Clicked: {text} (after dismissing dialog)",
                                f"Now at: {self._page.url}\nTitle: {await self._page.title()}",
                            ]
                            if diff:
                                parts.append(diff)
                            parts.append(context)
                            return {"type": "text", "text": "\n\n".join(parts)}
                    except Exception:
                        pass
            self._click_failures[text] = failure_count + 1
            return {"type": "text", "text": f"Click failed: {e}"}

        self._click_failures.pop(text, None)  # success — reset
        url_changed = self._page.url != self._last_page_url
        self._last_page_url = self._page.url
        context = await self._get_page_context(include_full_text=url_changed)
        parts = [
            f"Clicked: {text}{note}",
            f"Now at: {self._page.url}\nTitle: {await self._page.title()}",
        ]
        if diff:
            parts.append(diff)
        parts.append(context)
        return {"type": "text", "text": "\n\n".join(parts)}

    async def _click_at(self, inp: dict) -> dict:
        x, y = inp["x"], inp["y"]
        text_before = await self._page.inner_text("body")
        await self._page.mouse.click(x, y)
        await self._page.wait_for_timeout(500)
        text_after = await self._page.inner_text("body")
        diff = self._dom_diff(text_before, text_after)
        self._last_page_text = text_after
        url_changed = self._page.url != self._last_page_url
        self._last_page_url = self._page.url
        context = await self._get_page_context(include_full_text=url_changed)
        parts = [f"Clicked at ({x}, {y})\nNow at: {self._page.url}"]
        if diff:
            parts.append(diff)
        parts.append(context)
        return {"type": "text", "text": "\n\n".join(parts)}

    async def _type_text(self, inp: dict) -> dict:
        field = inp["field"]
        text = inp["text"]
        try:
            locator = self._page.get_by_placeholder(field)
            if await locator.count() == 0:
                locator = self._page.get_by_label(field)
            if await locator.count() == 0:
                locator = self._page.locator(f'[name="{field}"]')

            if await locator.count() == 0:
                return {"type": "text", "text": f"No input found: {field}. If this is a rich-text editor or contenteditable area, click it first then use keyboard_type instead."}

            await locator.first.fill(text)
        except Exception as e:
            return {"type": "text", "text": f"Type failed: {e}"}

        await self._page.wait_for_timeout(400)
        text_after = await self._page.inner_text("body")
        diff = self._dom_diff(self._last_page_text, text_after)
        self._last_page_text = text_after
        url_changed = self._page.url != self._last_page_url
        self._last_page_url = self._page.url
        result = f"Typed into {field}. Now at: {self._page.url}"
        if diff:
            result += f"\n\n{diff}"
        result += "\n\n" + await self._get_page_context(include_full_text=url_changed)
        return {"type": "text", "text": result}

    async def _keyboard_type(self, inp: dict) -> dict:
        text = inp["text"]
        submit = inp.get("submit", False)
        try:
            await self._page.keyboard.type(text, delay=30)
            if submit:
                await self._page.keyboard.press("Enter")
        except Exception as e:
            return {"type": "text", "text": f"keyboard_type failed: {e}"}

        await self._page.wait_for_timeout(500)
        text_after = await self._page.inner_text("body")
        diff = self._dom_diff(self._last_page_text, text_after)
        self._last_page_text = text_after
        url_changed = self._page.url != self._last_page_url
        self._last_page_url = self._page.url
        result = f"Typed via keyboard. Now at: {self._page.url}"
        if diff:
            result += f"\n\n{diff}"
        result += "\n\n" + await self._get_page_context(include_full_text=url_changed)
        return {"type": "text", "text": result}

    async def _extract_text(self, _inp: dict) -> dict:
        text = await self._page.inner_text("body")
        self._last_page_text = text
        # Truncate to avoid blowing context
        if len(text) > 4000:
            text = text[:4000] + "\n... [truncated]"
        url = self._page.url
        title = await self._page.title()
        return {
            "type": "text",
            "text": f"URL: {url}\nTitle: {title}\n\n{text}",
        }

    async def _list_elements(self, _inp: dict) -> dict:
        elements = await self._page.evaluate("""() => {
            function isVisible(el) {
                const style = window.getComputedStyle(el);
                if (style.display === 'none' || style.visibility === 'hidden') return false;
                if (parseFloat(style.opacity) < 0.1) return false;
                const rect = el.getBoundingClientRect();
                return rect.width > 0 && rect.height > 0;
            }
            function label(el) {
                return (el.innerText || el.value || '').trim().substring(0, 80)
                    || el.getAttribute('aria-label') || el.getAttribute('title') || '';
            }
            const results = [];
            document.querySelectorAll('a[href]').forEach(el => {
                if (!isVisible(el)) return;
                const text = label(el);
                if (text) results.push({type: 'link', text, href: el.href});
            });
            document.querySelectorAll('button, [role="button"], input[type="submit"]').forEach(el => {
                if (!isVisible(el)) return;
                const text = label(el);
                if (text) results.push({type: 'button', text});
            });
            document.querySelectorAll('input:not([type="hidden"]):not([type="submit"]), textarea, select').forEach(el => {
                if (!isVisible(el)) return;
                const label = el.placeholder || el.name || el.type || '';
                results.push({type: 'input', label: label.substring(0, 80)});
            });
            document.querySelectorAll('[contenteditable="true"]').forEach(el => {
                if (!isVisible(el)) return;
                const label = el.getAttribute('aria-label') || el.getAttribute('data-placeholder') || el.getAttribute('role') || 'editor';
                const text = el.innerText.trim().substring(0, 40);
                results.push({type: 'editor', label: label.substring(0, 80), text});
            });
            return results.slice(0, 30);
        }""")

        lines = []
        for el in elements:
            if el["type"] == "link":
                href = el.get("href", "")
                # Strip domain, keep path only to save tokens
                if href:
                    from urllib.parse import urlparse as _urlparse_href
                    _ph = _urlparse_href(href)
                    href = _ph.path + (f"?{_ph.query}" if _ph.query else "")
                suffix = f" → {href}" if href else ""
                lines.append(f"  [link] {el['text']}{suffix}")
            elif el["type"] == "button":
                lines.append(f"  [button] {el['text']}")
            elif el["type"] == "input":
                lines.append(f"  [input] {el['label']}")
            elif el["type"] == "editor":
                preview = f" — \"{el['text']}\"" if el.get('text') else ""
                lines.append(f"  [editor] {el['label']}{preview}")

        return {
            "type": "text",
            "text": f"Interactive elements on {self._page.url}:\n" + "\n".join(lines) if lines else "No interactive elements found.",
        }

    async def _scroll(self, inp: dict) -> dict:
        direction = inp["direction"]
        delta = -500 if direction == "up" else 500
        await self._page.mouse.wheel(0, delta)
        await self._page.wait_for_timeout(500)
        return {"type": "text", "text": f"Scrolled {direction}"}

    async def _screenshot(self, _inp: dict) -> dict:
        self._screenshot_count += 1
        filename = f"{self._screenshot_count:03d}_{await self._safe_page_name()}.png"
        filepath = self._screenshots_dir / filename

        screenshot_bytes = await self._page.screenshot(full_page=False)
        filepath.write_bytes(screenshot_bytes)

        # Track URL for diversity enforcement
        current_url = self._page.url
        self._screenshot_urls.append(current_url)

        # Track the domain we're actually on (handles redirects)
        from urllib.parse import urlparse as _urlparse
        current_host = _urlparse(self._page.url).hostname
        if current_host:
            self._allowed_domains.add(_base_domain(current_host))

        # Resize if either dimension exceeds the API limit
        img = Image.open(io.BytesIO(screenshot_bytes))
        w, h = img.size
        if max(w, h) > _MAX_SCREENSHOT_DIM:
            scale = _MAX_SCREENSHOT_DIM / max(w, h)
            img = img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            screenshot_bytes = buf.getvalue()

        b64 = base64.standard_b64encode(screenshot_bytes).decode("ascii")

        # Store for synthesis (keep up to 5 most recent)
        self._screenshot_data.append({
            "type": "base64",
            "media_type": "image/png",
            "data": b64,
            "_path": str(filepath),
        })
        if len(self._screenshot_data) > 5:
            self._screenshot_data.pop(0)

        return {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/png",
                "data": b64,
            },
            "path": str(filepath),
            "url": current_url,
        }

    async def _press_key(self, inp: dict) -> dict:
        key = inp["key"]
        # Validate each part of the combo (e.g. "Meta+k" → ["Meta", "k"])
        allowed_modifiers = {"Meta", "Control", "Alt", "Shift"}
        allowed_keys = {
            "Escape", "Enter", "Tab", "ArrowDown", "ArrowUp",
            "ArrowLeft", "ArrowRight", "Space", "Backspace", "Delete",
        }
        parts = key.split("+")
        final_key = parts[-1]
        modifiers = parts[:-1]
        # Allow single characters (a-z, 0-9, etc.) as the final key
        valid = (
            all(m in allowed_modifiers for m in modifiers)
            and (final_key in allowed_keys or final_key in allowed_modifiers or len(final_key) == 1)
        )
        if not valid:
            return {"type": "text", "text": f"Key '{key}' not allowed. Use combos like Meta+k, Control+a, or single keys like Escape, Enter, Tab."}
        await self._page.keyboard.press(key)
        await self._page.wait_for_timeout(400)
        text_after = await self._page.inner_text("body")
        diff = self._dom_diff(self._last_page_text, text_after)
        self._last_page_text = text_after
        url_changed = self._page.url != self._last_page_url
        self._last_page_url = self._page.url
        result = f"Pressed {key}. Now at: {self._page.url}"
        if diff:
            result += f"\n\n{diff}"
        result += "\n\n" + await self._get_page_context(include_full_text=url_changed)
        return {"type": "text", "text": result}

    def _dom_diff(self, before: str, after: str, max_lines: int = 80) -> str:
        """Return a unified diff of page text, truncated to max_lines."""
        if not before and not after:
            return ""
        a = before.strip().splitlines(keepends=True)
        b = after.strip().splitlines(keepends=True)
        diff_lines = list(difflib.unified_diff(a, b, fromfile="before", tofile="after", n=1))
        if not diff_lines:
            return ""
        # Skip the --- / +++ headers, keep only @@ hunks and +/- lines
        output = []
        for line in diff_lines[2:]:
            output.append(line.rstrip())
            if len(output) >= max_lines:
                output.append(f"... [diff truncated at {max_lines} lines]")
                break
        return "DOM diff:\n" + "\n".join(output)

    async def _get_page_context(self, include_full_text: bool = True) -> str:
        """Return combined page text + interactive elements as a single string.

        Appended automatically to navigate/click/press_key results so the
        agent can decide its next action without extra tool calls.

        When include_full_text is False (same-page interactions where the DOM
        diff already shows changes), the full page text is omitted to save tokens.
        """
        parts = []

        # Page text (truncated) — skip when URL hasn't changed and text is same
        try:
            text = await self._page.inner_text("body")
            if not include_full_text and text == self._last_page_text:
                parts.append("── Page text ──\n(unchanged)")
            else:
                self._last_page_text = text
                if len(text) > 2000:
                    text = text[:2000] + "\n... [truncated]"
                parts.append(f"── Page text ──\n{text}")
        except Exception:
            parts.append("── Page text ──\n(unable to extract)")

        # Interactive elements
        try:
            el_result = await self._list_elements({})
            parts.append(f"── Interactive elements ──\n{el_result.get('text', '')}")
        except Exception:
            pass

        return "\n\n".join(parts)

    async def _done(self, inp: dict) -> dict:
        # Enforce minimum screenshot diversity: need 3+ screenshots on distinct URLs
        from urllib.parse import urlparse as _urlparse
        unique_hosts_paths = {
            (_urlparse(u).hostname, _urlparse(u).path) for u in self._screenshot_urls
        }
        if len(unique_hosts_paths) < 3:
            return {
                "type": "text",
                "text": (
                    f"Cannot finish yet: you have {self._screenshot_count} screenshot(s) "
                    f"across {len(unique_hosts_paths)} unique page(s), but need at least 3 "
                    f"screenshots on 3 different pages. Take a screenshot on a page you "
                    f"haven't captured yet, then call done() again."
                ),
            }
        return {"type": "text", "text": f"Exploration complete. {inp.get('summary', '')}"}


    async def _safe_page_name(self) -> str:
        title = await self._page.title()
        name = title or self._page.url.split("/")[-1] or "page"
        # Sanitize
        return "".join(c if c.isalnum() or c in "-_" else "_" for c in name)[:40]

    @property
    def screenshot_count(self) -> int:
        return self._screenshot_count

    @property
    def screenshot_data(self) -> list[dict]:
        """Base64 screenshot data for passing to synthesis."""
        return self._screenshot_data

    # ── curl & shell ──

    async def _curl(self, inp: dict) -> dict:
        url = inp["url"]
        from urllib.parse import urlparse

        parsed = urlparse(url)
        if parsed.hostname and not self._is_allowed_domain(parsed.hostname):
            return {"type": "text", "text": f"Cannot fetch outside {', '.join(sorted(self._allowed_domains))}"}

        try:
            resp = await self._http_client.get(url)
            body = resp.text
            if len(body) > 20000:
                body = body[:20000] + "\n... [truncated at 20k chars]"
            return {
                "type": "text",
                "text": f"HTTP {resp.status_code} {url}\n\n{body}",
            }
        except Exception as e:
            return {"type": "text", "text": f"curl failed: {e}"}

    # Allowlist of safe text-processing commands
    _ALLOWED_COMMANDS = frozenset({
        "grep", "sed", "awk", "wc", "head", "tail",
        "sort", "uniq", "cut", "tr", "jq",
    })

    async def _shell(self, inp: dict) -> dict:
        command = inp["command"]
        stdin_text = inp["input"]

        # Validate: every command in the pipeline must be in the allowlist
        try:
            segments = command.split("|")
            for segment in segments:
                tokens = shlex.split(segment.strip())
                if not tokens:
                    return {"type": "text", "text": "Empty command segment"}
                binary = tokens[0]
                if binary not in self._ALLOWED_COMMANDS:
                    return {
                        "type": "text",
                        "text": f"Command '{binary}' not allowed. Allowed: {', '.join(sorted(self._ALLOWED_COMMANDS))}",
                    }
        except ValueError as e:
            return {"type": "text", "text": f"Invalid command syntax: {e}"}

        try:
            proc = await asyncio.create_subprocess_shell(
                command,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(input=stdin_text.encode()),
                timeout=10,
            )
            output = stdout.decode(errors="replace")
            if len(output) > 8000:
                output = output[:8000] + "\n... [truncated]"
            if stderr:
                output += f"\nstderr: {stderr.decode(errors='replace')[:500]}"
            return {"type": "text", "text": output or "(no output)"}
        except asyncio.TimeoutError:
            return {"type": "text", "text": "Command timed out (10s limit)"}
        except Exception as e:
            return {"type": "text", "text": f"shell failed: {e}"}
