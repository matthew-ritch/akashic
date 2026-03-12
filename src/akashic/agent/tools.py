"""Browser tools for the exploration agent."""

from __future__ import annotations

import asyncio
import base64
import shlex
from pathlib import Path

import httpx
from playwright.async_api import Page


class BrowserTools:
    """Wraps a Playwright page and provides tool functions for the LLM agent."""

    def __init__(self, page: Page, screenshots_dir: Path, allowed_domain: str):
        self._page = page
        self._screenshots_dir = screenshots_dir
        self._allowed_domain = allowed_domain
        self._screenshot_count = 0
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
                "Use this as your primary way to understand page content."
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
                "forms, inputs. Returns their text and type."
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
        handler = {
            "navigate": self._navigate,
            "click": self._click,
            "type_text": self._type_text,
            "extract_text": self._extract_text,
            "list_elements": self._list_elements,
            "scroll": self._scroll,
            "screenshot": self._screenshot,
            "done": self._done,
            "curl": self._curl,
            "shell": self._shell,
        }.get(tool_name)

        if handler is None:
            return {"type": "text", "text": f"Unknown tool: {tool_name}"}

        return await handler(tool_input)

    async def _navigate(self, inp: dict) -> dict:
        url = inp["url"]
        from urllib.parse import urlparse
        parsed = urlparse(url)
        if parsed.hostname and parsed.hostname != self._allowed_domain:
            return {"type": "text", "text": f"Cannot navigate outside {self._allowed_domain}"}

        try:
            await self._page.goto(url, wait_until="networkidle", timeout=15000)
        except Exception:
            await self._page.goto(url, wait_until="domcontentloaded", timeout=15000)

        return {
            "type": "text",
            "text": f"Navigated to: {self._page.url}\nTitle: {await self._page.title()}",
        }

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

            await locator.first.click(timeout=5000)
            await self._page.wait_for_load_state("networkidle", timeout=5000)
        except Exception as e:
            return {"type": "text", "text": f"Click failed: {e}"}

        return {
            "type": "text",
            "text": f"Clicked: {text}\nNow at: {self._page.url}\nTitle: {await self._page.title()}",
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
        text = await self._page.inner_text("body")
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
            const results = [];
            // Links
            document.querySelectorAll('a[href]').forEach(el => {
                const text = el.innerText.trim().substring(0, 80);
                if (text) results.push({type: 'link', text, href: el.href});
            });
            // Buttons
            document.querySelectorAll('button, [role="button"], input[type="submit"]').forEach(el => {
                const text = (el.innerText || el.value || '').trim().substring(0, 80);
                if (text) results.push({type: 'button', text});
            });
            // Inputs
            document.querySelectorAll('input:not([type="hidden"]):not([type="submit"]), textarea, select').forEach(el => {
                const label = el.placeholder || el.name || el.type || '';
                results.push({type: 'input', label: label.substring(0, 80)});
            });
            return results.slice(0, 50);
        }""")

        lines = []
        for el in elements:
            if el["type"] == "link":
                lines.append(f"[link] {el['text']}")
            elif el["type"] == "button":
                lines.append(f"[button] {el['text']}")
            elif el["type"] == "input":
                lines.append(f"[input] {el['label']}")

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

        screenshot_bytes = await self._page.screenshot(full_page=True)
        filepath.write_bytes(screenshot_bytes)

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

    async def _done(self, inp: dict) -> dict:
        return {"type": "text", "text": f"Exploration complete. {inp.get('summary', '')}"}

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
