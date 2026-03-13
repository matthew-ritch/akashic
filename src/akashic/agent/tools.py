"""Browser tools for the exploration agent."""

from __future__ import annotations

import asyncio
import base64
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
                "Returns the page title and URL after clicking."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "text": {
                        "type": "string",
                        "description": "The visible text of the element to click",
                    },
                },
                "required": ["text"],
            },
        },
        {
            "name": "type_text",
            "description": "Type text into an input field identified by its placeholder, label, or name.",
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
                "Press a keyboard key. Use 'Escape' to close modals/dropdowns, "
                "'Enter' to submit forms, 'Tab' to move focus."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "key": {
                        "type": "string",
                        "description": "Key name: Escape, Enter, Tab, ArrowDown, ArrowUp, Space",
                    },
                },
                "required": ["key"],
            },
        },
        {
            "name": "done",
            "description": "Signal that you have finished exploring and have enough observations to write the implicit spec.",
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
            "name": "dismiss_overlays",
            "description": (
                "Remove INVISIBLE browser-extension overlays (Grammarly, Loom widget, "
                "ad blockers) that block clicks. Only use this for extension-injected "
                "elements — NEVER for app modals, dialogs, or banners that contain "
                "readable content. For those, read their content and click their buttons."
            ),
            "input_schema": {
                "type": "object",
                "properties": {},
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
            "type_text": self._type_text,
            "extract_text": self._extract_text,
            "list_elements": self._list_elements,
            "scroll": self._scroll,
            "screenshot": self._screenshot,
            "press_key": self._press_key,
            "done": self._done,
            "dismiss_overlays": self._dismiss_overlays,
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

        # Brief settle time for JS frameworks to render overlays
        await self._page.wait_for_timeout(500)
        overlay_info = await self._describe_dom_change()
        result = f"Navigated to: {self._page.url}\nTitle: {await self._page.title()}"
        if overlay_info:
            result += f"\n\n⚠️  OVERLAY DETECTED after navigation:\n{overlay_info}"
        return {"type": "text", "text": result}

    async def _click(self, inp: dict) -> dict:
        text = inp["text"]
        try:
            # Try role-based first, then text-based
            locator = self._page.get_by_role("link", name=text)
            if await locator.count() == 0:
                locator = self._page.get_by_role("button", name=text)
            if await locator.count() == 0:
                locator = self._page.get_by_text(text, exact=False)

            if await locator.count() == 0:
                return {"type": "text", "text": f"No element found with text: {text}"}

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
            return {
                "type": "text",
                "text": (
                    f"Clicked: {text} (opened new tab)\n"
                    f"Now at: {self._page.url}\nTitle: {await self._page.title()}"
                ),
            }
        except Exception:
            # No new tab — normal same-tab navigation
            pass

        try:
            locator = self._page.get_by_role("link", name=text)
            if await locator.count() == 0:
                locator = self._page.get_by_role("button", name=text)
            if await locator.count() == 0:
                locator = self._page.get_by_text(text, exact=False)

            if await locator.count() == 0:
                return {"type": "text", "text": f"No element found with text: {text}"}

            # Snapshot state before click
            url_before = self._page.url
            text_before = await self._page.inner_text("body")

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

            if url_after != url_before:
                note = ""
                # Still check for overlays on the new page
                dom_change = await self._describe_dom_change()
                suffix = f"\n\n{dom_change}" if dom_change else ""
            else:
                # Detect what changed — compare text snapshots
                dom_change = await self._describe_dom_change()
                if dom_change:
                    note = " (overlay/modal appeared)"
                    suffix = f"\n\n{dom_change}"
                elif text_before != text_after:
                    note = " (page content changed)"
                    # Show what text was added (new lines not in old text)
                    old_lines = set(text_before.strip().splitlines())
                    new_lines = [l for l in text_after.strip().splitlines() if l.strip() and l not in old_lines]
                    if new_lines:
                        diff_preview = "\n".join(new_lines[:30])
                        suffix = f"\n\nNew content appeared:\n{diff_preview}"
                    else:
                        # Content was removed (section collapsed)
                        removed_lines = [l for l in text_before.strip().splitlines() if l.strip() and l not in set(text_after.strip().splitlines())]
                        if removed_lines:
                            diff_preview = "\n".join(removed_lines[:20])
                            suffix = f"\n\nContent collapsed/removed:\n{diff_preview}"
                        else:
                            suffix = f"\n\nPage content after click:\n{text_after.strip()[:600]}"
                else:
                    note = " (URL unchanged — JS interaction)"
                    suffix = "\n\nNo visible DOM change detected."
        except Exception as e:
            return {"type": "text", "text": f"Click failed: {e}"}

        return {
            "type": "text",
            "text": f"Clicked: {text}{note}\nNow at: {self._page.url}\nTitle: {await self._page.title()}{suffix}",
        }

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
                return {"type": "text", "text": f"No input found: {field}"}

            await locator.first.fill(text)
        except Exception as e:
            return {"type": "text", "text": f"Type failed: {e}"}

        return {"type": "text", "text": f"Typed into {field}"}

    async def _extract_text(self, _inp: dict) -> dict:
        # Check for visible modals/overlays first
        overlay_info = await self._describe_dom_change()

        text = await self._page.inner_text("body")
        # Truncate to avoid blowing context
        if len(text) > 4000:
            text = text[:4000] + "\n... [truncated]"
        url = self._page.url
        title = await self._page.title()

        header = f"URL: {url}\nTitle: {title}"
        if overlay_info:
            header += (
                f"\n\n⚠️  ACTIVE OVERLAY DETECTED — interact with it before the page behind it:\n"
                f"{overlay_info}"
                f"\n{'─' * 40}\n"
            )
        return {
            "type": "text",
            "text": f"{header}\n\n{text}",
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
            // Find the topmost visible modal/overlay container
            const modalRoot = document.querySelector(
                '[role="dialog"]:not([hidden]), [role="alertdialog"]:not([hidden]), ' +
                'dialog[open], [aria-modal="true"]'
            ) || (() => {
                const candidates = document.querySelectorAll(
                    '[class*="modal" i], [class*="dialog" i], [class*="drawer" i], ' +
                    '[class*="popup" i], [class*="overlay" i], [class*="sheet" i], ' +
                    '[class*="backdrop" i]'
                );
                for (const el of candidates) {
                    if (isVisible(el) && el.innerText.trim().length > 20) return el;
                }
                return null;
            })();
            const hasModal = modalRoot && isVisible(modalRoot);

            function collect(root, inModal) {
                const results = [];
                root.querySelectorAll('a[href]').forEach(el => {
                    if (!isVisible(el)) return;
                    const text = el.innerText.trim().substring(0, 80);
                    if (text) results.push({type: 'link', text, href: el.href, inModal});
                });
                root.querySelectorAll('button, [role="button"], input[type="submit"]').forEach(el => {
                    if (!isVisible(el)) return;
                    const text = (el.innerText || el.value || '').trim().substring(0, 80);
                    if (text) results.push({type: 'button', text, inModal});
                });
                root.querySelectorAll('input:not([type="hidden"]):not([type="submit"]), textarea, select').forEach(el => {
                    if (!isVisible(el)) return;
                    const label = el.placeholder || el.name || el.type || '';
                    results.push({type: 'input', label: label.substring(0, 80), inModal});
                });
                return results;
            }

            if (hasModal) {
                const modalEls = collect(modalRoot, true);
                const pageEls = collect(document.body, false)
                    .filter(e => !modalRoot.contains(
                        // re-find the element in the DOM to check containment
                        [...document.querySelectorAll(
                            e.type === 'link' ? 'a[href]' :
                            e.type === 'button' ? 'button, [role="button"], input[type="submit"]' :
                            'input:not([type="hidden"]):not([type="submit"]), textarea, select'
                        )].find(dom => {
                            if (e.type === 'link') return dom.innerText.trim().substring(0, 80) === e.text;
                            if (e.type === 'button') return (dom.innerText || dom.value || '').trim().substring(0, 80) === e.text;
                            return (dom.placeholder || dom.name || dom.type || '').substring(0, 80) === e.label;
                        }) || document.body
                    ));
                return [...modalEls.slice(0, 30), ...pageEls.slice(0, 20)];
            }
            return collect(document.body, false).slice(0, 50);
        }""")

        lines = []
        has_modal_elements = any(el.get("inModal") for el in elements)
        if has_modal_elements:
            lines.append("⚠️  MODAL/OVERLAY IS OPEN — interact with these elements first:")
        for el in elements:
            prefix = "  [MODAL] " if el.get("inModal") else "  "
            if has_modal_elements and not el.get("inModal") and lines and lines[-1] != "── Page elements behind overlay: ──":
                lines.append("── Page elements behind overlay: ──")
            if el["type"] == "link":
                lines.append(f"{prefix}[link] {el['text']}")
            elif el["type"] == "button":
                lines.append(f"{prefix}[button] {el['text']}")
            elif el["type"] == "input":
                lines.append(f"{prefix}[input] {el['label']}")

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
        return {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/png",
                "data": b64,
            },
            "path": str(filepath),
        }

    async def _press_key(self, inp: dict) -> dict:
        key = inp["key"]
        allowed = {"Escape", "Enter", "Tab", "ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "Space"}
        if key not in allowed:
            return {"type": "text", "text": f"Key '{key}' not allowed. Use one of: {', '.join(sorted(allowed))}"}
        await self._page.keyboard.press(key)
        await self._page.wait_for_timeout(400)
        dom_change = await self._describe_dom_change()
        result = f"Pressed {key}. Now at: {self._page.url}"
        if dom_change:
            result += f"\n\n{dom_change}"
        return {"type": "text", "text": result}

    async def _describe_dom_change(self) -> str:
        """Summarise visible modals, dialogs, drawers, or newly visible overlays."""
        try:
            summary = await self._page.evaluate(
                """() => {
                function isVisible(el) {
                    const style = window.getComputedStyle(el);
                    if (style.display === 'none' || style.visibility === 'hidden') return false;
                    if (parseFloat(style.opacity) < 0.1) return false;
                    const rect = el.getBoundingClientRect();
                    return rect.width > 0 && rect.height > 0;
                }
                const parts = [];
                const dialogs = document.querySelectorAll(
                    '[role="dialog"], [role="alertdialog"], dialog[open]'
                );
                dialogs.forEach(d => {
                    if (isVisible(d)) {
                        const text = d.innerText.trim().substring(0, 600);
                        parts.push('MODAL/DIALOG visible:\\n' + text);
                    }
                });
                if (parts.length === 0) {
                    const candidates = document.querySelectorAll(
                        '[class*="modal" i], [class*="dialog" i], [class*="drawer" i], ' +
                        '[class*="popup" i], [class*="overlay" i], [class*="sheet" i], ' +
                        '[class*="backdrop" i], [class*="lightbox" i], ' +
                        '[data-modal], [data-dialog], [data-overlay], ' +
                        '[aria-modal="true"]'
                    );
                    candidates.forEach(el => {
                        if (isVisible(el)) {
                            const text = el.innerText.trim().substring(0, 400);
                            if (text.length > 20) parts.push('OVERLAY visible:\\n' + text);
                        }
                    });
                }
                // Detect high-z-index fixed/absolute overlays even without modal classes
                if (parts.length === 0) {
                    document.querySelectorAll('body > div, body > aside, body > section').forEach(el => {
                        const style = window.getComputedStyle(el);
                        const z = parseInt(style.zIndex, 10);
                        if (z > 100 && (style.position === 'fixed' || style.position === 'absolute') && isVisible(el)) {
                            const text = el.innerText.trim().substring(0, 400);
                            if (text.length > 20) parts.push('OVERLAY visible (z-index ' + z + '):\\n' + text);
                        }
                    });
                }
                // Detect open menus, popovers, listboxes, and dropdowns
                const menuSelectors = [
                    '[role="menu"]:not([hidden])',
                    '[role="listbox"]:not([hidden])',
                    '[role="combobox"][aria-expanded="true"]',
                    '[role="tooltip"]:not([hidden])',
                    '[data-radix-popper-content-wrapper]',
                    '[data-popover-open]',
                    '[class*="popover" i]:not([hidden])',
                    '[class*="dropdown" i][class*="open" i]',
                    '[class*="dropdown" i][class*="show" i]',
                    '[class*="menu" i][class*="open" i]',
                    '[aria-expanded="true"] + [role="listbox"]',
                    '[aria-expanded="true"] + [role="menu"]',
                ];
                menuSelectors.forEach(sel => {
                    try {
                        document.querySelectorAll(sel).forEach(el => {
                            if (isVisible(el)) {
                                const text = el.innerText.trim().substring(0, 500);
                                if (text.length > 10) {
                                    const items = [...el.querySelectorAll(
                                        '[role="menuitem"], [role="option"], li, a, button'
                                    )].filter(isVisible).map(i => i.innerText.trim().split('\n')[0]).filter(t => t.length > 0).slice(0, 15);
                                    if (items.length > 0) {
                                        parts.push('DROPDOWN/MENU open — items:\\n' + items.join('\\n'));
                                    } else {
                                        parts.push('DROPDOWN/MENU visible:\\n' + text);
                                    }
                                }
                            }
                        });
                    } catch(e) {}
                });
                // Fallback: check activeElement context
                const active = document.activeElement;
                if (active && active !== document.body) {
                    const listbox = active.closest('[role="listbox"], [role="menu"], [role="combobox"]')
                        || document.querySelector('[role="listbox"]:not([hidden]), [role="menu"]:not([hidden])');
                    if (listbox && isVisible(listbox)) {
                        const text = listbox.innerText.trim().substring(0, 400);
                        if (!parts.some(p => p.includes(text.substring(0, 50)))) {
                            parts.push('DROPDOWN/MENU visible:\\n' + text);
                        }
                    }
                }
                // Deduplicate
                return [...new Set(parts)].join('\\n\\n');
            }"""
            )
        except Exception:
            return ""
        return summary or ""

    async def _done(self, inp: dict) -> dict:
        return {"type": "text", "text": f"Exploration complete. {inp.get('summary', '')}"}

    async def _dismiss_overlays(self, _inp: dict) -> dict:
        """Remove extension-injected shadow-DOM overlays and any visible modals."""
        try:
            result = await self._page.evaluate("""() => {
                let removed = 0;
                document.querySelectorAll('body > *').forEach(el => {
                    const tag = el.tagName.toLowerCase();
                    if (tag.includes('-') && el.shadowRoot) {
                        el.remove();
                        removed++;
                    }
                });
                const highZ = document.querySelectorAll('body > div, body > aside, body > section');
                highZ.forEach(el => {
                    const style = window.getComputedStyle(el);
                    const z = parseInt(style.zIndex, 10);
                    if (z > 9000 && style.position === 'fixed') {
                        el.remove();
                        removed++;
                    }
                });
                return removed;
            }""")
        except Exception:
            result = 0
        if result:
            return {"type": "text", "text": f"Removed {result} overlay element(s). Try your action again."}
        return {"type": "text", "text": "No extension overlays found. Try press_key('Escape') to close modals."}

    async def _safe_page_name(self) -> str:
        title = await self._page.title()
        name = title or self._page.url.split("/")[-1] or "page"
        # Sanitize
        return "".join(c if c.isalnum() or c in "-_" else "_" for c in name)[:40]

    @property
    def screenshot_count(self) -> int:
        return self._screenshot_count

    # ── curl & shell ──

    async def _curl(self, inp: dict) -> dict:
        url = inp["url"]
        from urllib.parse import urlparse

        parsed = urlparse(url)
        if parsed.hostname and parsed.hostname != self._allowed_domain:
            return {"type": "text", "text": f"Cannot fetch outside {self._allowed_domain}"}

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
