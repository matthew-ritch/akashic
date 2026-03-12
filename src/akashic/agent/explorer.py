"""Agentic browser exploration — LLM drives Playwright via tool use."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

from playwright.async_api import async_playwright

from akashic.agent.auth import handle_auth
from akashic.agent.tools import BrowserTools
from akashic.config import ScanConfig
from akashic.llm import create_llm_client
from akashic.models import ExplorationAction, ExplorationLog, SiteMap

EXPLORATION_SYSTEM_PROMPT = """\
You are a product analyst experiencing a web application for the first time.

Your persona: {persona_description}

Your goal: explore this app thoroughly and understand what it communicates about \
its purpose, audience, priorities, and workflows. You are NOT testing it or \
judging it — you are observing what it says to someone like you.

You have a site map from an initial crawl (provided below). Use it as a starting \
point, but explore freely — click things, try workflows, notice what's prominent \
and what's buried.

As you explore, narrate your observations after each action:
- What does this page seem to be for?
- What stands out? What's confusing?
- What would someone like you (your persona) think or feel here?
- What's easy to find? What's buried?
- What terminology is used? Is it clear to your persona?

TOOL USAGE:
- Use extract_text() and list_elements() as your PRIMARY way to understand pages.
- Call screenshot() ONLY when you need visual information that text cannot convey:
  layout, color semantics, visual hierarchy, emotional register, charts, images.
- Do NOT screenshot every page. Most pages you can understand from text.
- Use curl() to fetch raw HTML or JSON from API endpoints you discover.
- Use shell() to process large outputs — e.g. pipe extract_text or curl results
  through grep to count keyword occurrences, filter for specific patterns, or
  extract structure. Allowed commands: grep, sed, awk, wc, head, tail, sort,
  uniq, cut, tr, jq. Combine with pipes.

SAFETY:
- Do NOT click anything that looks destructive (delete, remove, cancel subscription).
- Do NOT submit payment forms.
- Do NOT navigate away from the target domain.
- You may fill forms with placeholder data for exploration (name: "Test User").

When you have explored enough to fill a full product spec (identity, user, value \
hierarchy, workflows, onboarding, emotional register), call the done() tool. \
Stop after {max_steps} actions maximum.
"""


async def run_exploration(
    config: ScanConfig,
    site_map: SiteMap,
    screenshots_dir: Path,
) -> tuple[ExplorationLog, str]:
    """
    Run the agentic browser exploration.

    Returns the exploration log and the full transcript text
    for use in spec synthesis.
    """
    llm = create_llm_client(
        api_key=config.llm_api_key,
        model=config.llm_model,
        base_url=config.llm_base_url,
    )
    domain = urlparse(config.target_url).hostname

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        context = await browser.new_context(
            viewport={"width": 1280, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
        )
        page = await context.new_page()

        # Auth
        await handle_auth(page, context, config)

        # Navigate to target
        try:
            await page.goto(config.target_url, wait_until="networkidle", timeout=15000)
        except Exception:
            await page.goto(config.target_url, wait_until="domcontentloaded", timeout=15000)

        tools = BrowserTools(page, screenshots_dir, allowed_domain=domain)

        # Build site map context
        site_map_text = _format_site_map(site_map)

        system_prompt = EXPLORATION_SYSTEM_PROMPT.format(
            persona_description=config.persona_description,
            max_steps=config.max_exploration_steps,
        )

        # Initial message with site map and starting context
        messages = [
            {
                "role": "user",
                "content": (
                    f"You are now on: {config.target_url}\n\n"
                    f"Site map from initial crawl:\n{site_map_text}\n\n"
                    "Begin exploring. Start by using extract_text() and list_elements() "
                    "to understand the landing page."
                ),
            }
        ]

        exploration_log = ExplorationLog()
        transcript_parts: list[str] = []
        step = 0

        while step < config.max_exploration_steps:
            # Call the LLM
            response = await llm.chat(
                model=config.llm_model,
                max_tokens=2048,
                system=system_prompt,
                tools=BrowserTools.TOOL_DEFINITIONS,
                messages=messages,
            )

            # Append assistant message in provider-neutral format
            messages.append(llm.format_assistant_message(response))

            # Separate text and tool_use blocks
            text_blocks = [b for b in response.content if b.type == "text"]
            tool_use_blocks = [b for b in response.content if b.type == "tool_use"]

            # Capture any narration
            for tb in text_blocks:
                if tb.text:
                    transcript_parts.append(tb.text)

            if not tool_use_blocks:
                # Model is done talking, no tools — we're finished
                break

            # Execute each tool call
            tool_results = []
            for block in tool_use_blocks:
                tc = block.tool_call
                step += 1
                tool_name = tc.name
                tool_input = tc.input

                # Check for done signal
                if tool_name == "done":
                    result = await tools.execute(tool_name, tool_input)
                    exploration_log.actions.append(
                        ExplorationAction(
                            step=step,
                            action="done",
                            observation=tool_input.get("summary", ""),
                        )
                    )
                    transcript_parts.append(f"[DONE] {tool_input.get('summary', '')}")
                    exploration_log.total_steps = step
                    exploration_log.screenshots_taken = tools.screenshot_count
                    transcript = "\n\n".join(transcript_parts)

                    await browser.close()
                    return exploration_log, transcript

                # Execute the tool
                result = await tools.execute(tool_name, tool_input)

                # Log the action
                action = ExplorationAction(
                    step=step,
                    action=tool_name,
                    target=tool_input.get("url") or tool_input.get("text") or tool_input.get("field"),
                    screenshot_path=result.get("path") if result.get("type") == "image" else None,
                )
                exploration_log.actions.append(action)

                # Build tool result
                if result.get("type") == "image":
                    tool_results.append({
                        "tool_call_id": tc.id,
                        "content": [
                            {
                                "type": "image",
                                "source": result["source"],
                            },
                            {
                                "type": "text",
                                "text": f"Screenshot saved. URL: {page.url}",
                            },
                        ],
                    })
                    transcript_parts.append(f"[Step {step}] screenshot() at {page.url}")
                else:
                    tool_results.append({
                        "tool_call_id": tc.id,
                        "content": result.get("text", ""),
                    })
                    text_preview = (result.get("text", ""))[:200]
                    transcript_parts.append(
                        f"[Step {step}] {tool_name}({tool_input}) → {text_preview}"
                    )

                if step >= config.max_exploration_steps:
                    break

            messages.append(llm.format_tool_results(tool_results))

        exploration_log.total_steps = step
        exploration_log.screenshots_taken = tools.screenshot_count
        transcript = "\n\n".join(transcript_parts)

        await browser.close()

    return exploration_log, transcript


def _format_site_map(site_map: SiteMap) -> str:
    """Format the site map for injection into the agent prompt."""
    lines = [f"Root: {site_map.root_url}", f"Total pages discovered: {len(site_map.pages)}", ""]

    for p in site_map.pages[:20]:  # Cap to avoid filling context
        lines.append(f"  {p.url}")
        if p.title:
            lines.append(f"    Title: {p.title}")
        if p.nav_links:
            lines.append(f"    Nav: {', '.join(p.nav_links[:10])}")
        if p.headings:
            lines.append(f"    Headings: {', '.join(p.headings[:5])}")
        if p.button_labels:
            lines.append(f"    Buttons: {', '.join(p.button_labels[:5])}")
        lines.append(f"    Text preview: {p.text_snippet[:150]}")
        lines.append("")

    return "\n".join(lines)
