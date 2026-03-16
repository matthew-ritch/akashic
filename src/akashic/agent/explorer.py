"""Agentic browser exploration — LLM drives Playwright via tool use."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

from playwright.async_api import Page, async_playwright

from dataclasses import dataclass, field as dc_field

from akashic.agent.auth import handle_auth
from akashic.agent.tools import BrowserTools
from akashic.config import AuthMethod, ScanConfig
from akashic.llm import create_llm_client
from akashic.models import ExplorationAction, ExplorationLog, SiteMap


# ── Structured transcript for compact synthesis input ────────────────────

@dataclass
class TranscriptEntry:
    """A single exploration step, stored compactly for synthesis."""
    step: int
    url: str
    action: str
    target: str | None = None
    observation: str = ""
    result_summary: str = ""
    is_bot_failure: bool = False


def _format_structured_transcript(entries: list[TranscriptEntry]) -> str:
    """Format transcript entries into a compact string for synthesis."""
    lines: list[str] = []
    current_url = ""
    for e in entries:
        if e.url != current_url:
            lines.append(f"\n## {e.url}")
            current_url = e.url
        tag = "[BOT] " if e.is_bot_failure else ""
        target = f"({e.target})" if e.target else ""
        lines.append(f"  {tag}{e.action}{target} → {e.result_summary}")
        if e.observation:
            # Compact observation — one line, trimmed
            obs = e.observation.replace("\n", " ").strip()[:200]
            lines.append(f"    > {obs}")
    return "\n".join(lines)


# ── Sliding window for message history ───────────────────────────────────

# Number of recent turn-pairs (assistant + tool_result) to keep in context.
_MESSAGE_WINDOW_SIZE = 10


def _apply_sliding_window(
    messages: list[dict],
    transcript_entries: list[TranscriptEntry],
    evicted_up_to_step: int,
) -> tuple[list[dict], int]:
    """Trim old messages, keeping the first message + last N turn pairs.

    Returns (trimmed_messages, new_evicted_up_to_step).
    Turn pairs = (assistant, user/tool_result).  The first user message
    (index 0, containing guidance + site map) is always preserved.
    """
    # +1 for the initial user message; each turn pair = 2 messages
    min_messages = 1 + _MESSAGE_WINDOW_SIZE * 2
    if len(messages) <= min_messages:
        return messages, evicted_up_to_step

    # Messages to evict: everything between [0] and the tail window
    keep_tail = messages[-(_MESSAGE_WINDOW_SIZE * 2):]

    # Build a compact summary from transcript entries for evicted steps
    evicted_entries = [
        e for e in transcript_entries
        if e.step > evicted_up_to_step
        # Only include entries whose steps fall outside the kept window
        and e.step <= (transcript_entries[-1].step - _MESSAGE_WINDOW_SIZE)
    ]

    if evicted_entries:
        summary_lines = ["[Previous exploration — condensed]"]
        current_url = ""
        for e in evicted_entries:
            if e.url != current_url:
                summary_lines.append(f"  @ {e.url}")
                current_url = e.url
            obs_short = e.observation.replace("\n", " ").strip()[:80] if e.observation else ""
            obs_part = f" — {obs_short}" if obs_short else ""
            summary_lines.append(f"  step {e.step}: {e.action}({e.target or ''}){obs_part}")
        new_evicted_step = evicted_entries[-1].step

        summary_msg = {
            "role": "user",
            "content": "\n".join(summary_lines),
        }
        return [messages[0], summary_msg] + keep_tail, new_evicted_step

    return [messages[0]] + keep_tail, evicted_up_to_step

EXPLORATION_SYSTEM_PROMPT = """\
You are a product analyst experiencing a web application for the first time.

Your persona: {persona_description}

Your goal: explore this app thoroughly and understand what it communicates about \
its purpose, audience, priorities, and workflows. You are NOT testing it or \
judging it — you are observing what it says to someone like you.

RULES:
- Be factual and direct — field notes, not a review. No hype words.
- Visit 5+ distinct sections. Breadth first, then depth.
- Take 3+ screenshots on different pages (layout, workflow, secondary feature).
- After click/navigate, read the DOM diff and page context provided automatically.
- Only call extract_text()/list_elements() after scroll().
- Call multiple tools per turn for predictable sequences.
- Max {max_steps} actions. Call done() when you have enough to fill the spec.
{extra_instruction_block}
"""


EXPLORATION_GUIDANCE = """\
## Exploration Strategy
- Cover: primary nav, a core workflow (create something), settings/account, \
onboarding/help, and at least one secondary feature.
- BREADTH FIRST: After 2-3 areas, check what nav items you haven't visited. \
Aim for 5+ distinct sections before deep dives.
- Don't spend more than 5 actions on a single page. If clicks keep failing, move on.
- COVERAGE CHECKLIST before done():
  □ Primary navigation / home dashboard
  □ A core content page (document, database, or project)
  □ A creation workflow (create something new end-to-end)
  □ Settings, account, or profile
  □ Help, onboarding, or "getting started" content

## Narration
After each action, note: What is this page for? What stands out or confuses? \
What would your persona think? What's easy to find vs. buried? What terminology is used?

## Tool Usage
- After navigate(), click(), type_text(), press_key() you get: DOM diff, page text, \
interactive elements. No need for extract_text()/list_elements().
- After click(), READ the DOM diff — it shows what changed. Click items from the diff, \
don't guess names.
- Screenshots: early (layout/colors), mid (key workflow), late (secondary feature). \
Never screenshot same page twice unless visual state materially changed.
- Use curl() for raw HTML/JSON. Use shell() (grep, sed, awk, wc, jq, etc.) to filter output.

## Media / Recorder Flows
- Camera/mic pre-granted with synthetic stream. If app has recording/media-capture, \
enter it, screenshot immediately, narrate, then move on.

## Click Tips
- click() matches by visible text. On failure, the error shows matches — retry with \
more specific text. After 2 failures on same target, use navigate() with a URL instead.
- After "No element found", check the interactive elements list for exact text.
- NEVER say "overlay" — click problems are text ambiguity.

## Navigation Tips
- NEVER navigate to bare root domain — it may redirect to marketing/login. \
Click "Home" or use a workspace URL instead.

## Modals and Dialogs
- Read and narrate dialog content before interacting. Press Escape only after \
documenting and when no productive button exists. Accept cookie banners.

## Safety
- No destructive actions (delete, cancel subscription). No payment forms. \
Stay on target domain. Only type in search/chat/exploration fields. \
Don't modify existing entity names. May use placeholder data.\
"""


async def run_exploration(
    config: ScanConfig,
    screenshots_dir: Path,
    on_step: Callable[[int, int, str, str], None] | None = None,
    on_text: Callable[[str], None] | None = None,
    on_recon: Callable[[int], None] | None = None,
    on_auth_prompt: Callable[[], None] | None = None,
    scan_dir: Path | None = None,
) -> tuple[ExplorationLog, str, SiteMap, list[dict]]:
    """
    Run the agentic browser exploration.

    Handles auth, then runs Playwright-based recon on the rendered DOM
    (so SPAs are properly crawled), then launches the LLM-driven exploration.

    on_step(step, max_steps, tool_name, target) is called after each tool execution.
    on_text(text) is called whenever the agent narrates an observation.
    on_recon(route_count) is called after recon finishes.
    on_auth_prompt() is called when manual auth is waiting for user input.
    scan_dir, if provided, receives incremental transcript + log flushes after each turn.

    Returns (exploration_log, transcript, site_map, screenshot_data).
    """
    llm = create_llm_client(
        api_key=config.llm_api_key,
        model=config.llm_model,
        base_url=config.llm_base_url,
    )
    target_domain = urlparse(config.target_url).hostname

    async with async_playwright() as pw:
        chromium_args = [
            # Disable the "Chrome is being controlled by automated software" banner
            "--disable-infobars",
            # Prevent any real device enumeration
            "--disable-dev-shm-usage",
            # Prevent Google OAuth from blocking sign-in
            "--disable-blink-features=AutomationControlled",
        ]
        if config.fake_ui_for_media_stream:
            # Auto-accept camera/mic permission prompts inside the browser
            chromium_args.append("--use-fake-ui-for-media-stream")
        if config.fake_device_for_media_stream:
            # Supply a synthetic test-card stream instead of a real device
            chromium_args.append("--use-fake-device-for-media-stream")

        # For manual auth, use a persistent profile so Google OAuth works
        # (and so login state survives across runs).
        use_persistent = config.auth_method == AuthMethod.MANUAL
        user_data_dir = Path(config.output_dir) / ".browser_profile"

        # Resolve storage state file (saved via `akashic login`)
        storage_state_path = None
        if config.auth_method == AuthMethod.STORAGE_STATE and config.auth_state_path:
            storage_state_path = config.auth_state_path

        if use_persistent:
            user_data_dir.mkdir(parents=True, exist_ok=True)
            context = await pw.chromium.launch_persistent_context(
                user_data_dir=str(user_data_dir),
                headless=config.headless,
                args=chromium_args,
                viewport={"width": 1280, "height": 900},
                user_agent=(
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                ),
                permissions=["camera", "microphone"],
            )
            page = context.pages[0] if context.pages else await context.new_page()
            browser = None  # persistent context manages its own browser
            # Persistent profiles can cache "ask" permission state that
            # overrides the permissions kwarg — force-grant via API.
            target_origin = f"{urlparse(config.target_url).scheme}://{urlparse(config.target_url).hostname}"
            await context.grant_permissions(["camera", "microphone"], origin=target_origin)
        else:
            browser = await pw.chromium.launch(
                headless=config.headless,
                args=chromium_args,
            )
            ctx_kwargs: dict = dict(
                viewport={"width": 1280, "height": 900},
                user_agent=(
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                ),
                permissions=["camera", "microphone"],
            )
            if storage_state_path:
                ctx_kwargs["storage_state"] = storage_state_path
            context = await browser.new_context(**ctx_kwargs)
            page = await context.new_page()

        # Navigate to target first (manual auth needs a visible page).
        # Use domcontentloaded — networkidle can hang on SPAs that keep
        # long-polling, and it delays the manual auth prompt.
        try:
            await page.goto(config.target_url, wait_until="domcontentloaded", timeout=15000)
        except Exception:
            await page.goto(config.target_url, wait_until="commit", timeout=15000)

        # Auth
        await handle_auth(page, config, on_prompt=on_auth_prompt)

        # Remove browser-extension injected overlays (shadow DOM hosts from
        # extensions like Loom, Grammarly, etc.) that block page interaction.
        await _strip_extension_overlays(page)

        # After manual auth the page URL may have changed (e.g. redirected
        # to a dashboard).  Capture wherever you actually are now.
        current_url = page.url

        # --- Recon (post-auth) ---
        # Run Playwright-based recon using the live rendered DOM so that
        # SPAs (React, Next.js, etc.) are properly crawled.
        from akashic.scanner.recon import run_browser_recon
        site_map = await run_browser_recon(
            page,
            current_url,
            verbose=config.verbose,
        )
        if on_recon:
            on_recon(len(site_map.pages))
        # Persist site map
        if scan_dir:
            (scan_dir / "site_map.json").write_text(site_map.model_dump_json(indent=2))

        # Allow both the original target domain and wherever redirects landed
        allowed_domains = {target_domain}
        current_host = urlparse(current_url).hostname
        if current_host:
            allowed_domains.add(current_host)
        tools = BrowserTools(page, screenshots_dir, allowed_domains=allowed_domains, debug=config.debug)

        # Build site map context
        site_map_text = _format_site_map(site_map)

        system_prompt = EXPLORATION_SYSTEM_PROMPT.format(
            persona_description=config.persona_description,
            max_steps=config.max_exploration_steps,
            extra_instruction_block=(
                f"\nADDITIONAL INSTRUCTION:\n{config.extra_instruction}"
                if config.extra_instruction else ""
            ),
        )

        # Build auth context note for the initial message
        if config.auth_method == AuthMethod.MANUAL:
            auth_note = (
                "A human just logged in for you manually. You are now authenticated "
                f"and the browser is on: {current_url}\n"
                "Do NOT try to sign in or log in again — you are already inside the app.\n\n"
            )
        else:
            auth_note = ""

        # Capture initial page context so the agent can act immediately
        initial_context = await tools._get_page_context()

        # Initial message with detailed guidance + site map + starting context.
        # Detailed guidance is sent once here (not in system prompt) to save
        # tokens on subsequent turns.
        messages = [
            {
                "role": "user",
                "content": (
                    f"{EXPLORATION_GUIDANCE}\n\n"
                    f"{auth_note}"
                    f"You are now on: {current_url}\n\n"
                    f"Site map from initial crawl:\n{site_map_text}\n\n"
                    f"{initial_context}\n\n"
                    "Begin exploring."
                ),
            }
        ]

        exploration_log = ExplorationLog()
        transcript_parts: list[str] = []  # raw transcript for disk (backward compat)
        transcript_entries: list[TranscriptEntry] = []  # structured for synthesis
        evicted_up_to_step = 0
        step = 0

        while step < config.max_exploration_steps:
            # Apply sliding window to keep message history bounded
            messages, evicted_up_to_step = _apply_sliding_window(
                messages, transcript_entries, evicted_up_to_step,
            )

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

            # Capture narration but don't print yet — print after tools execute
            pending_observation = []
            for tb in text_blocks:
                if tb.text:
                    transcript_parts.append(tb.text)
                    pending_observation.append(tb.text)
            observation_text = "\n\n".join(pending_observation)

            if not tool_use_blocks:
                # Model is done talking, no tools — print narration now and finish
                if on_text:
                    for text in pending_observation:
                        on_text(text)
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
                    if on_step:
                        on_step(step, config.max_exploration_steps, "done", "exploration complete")
                    if on_text:
                        for text in pending_observation:
                            on_text(text)
                        pending_observation = []
                    result = await tools.execute(tool_name, tool_input)
                    exploration_log.actions.append(
                        ExplorationAction(
                            step=step,
                            action="done",
                            observation=tool_input.get("summary", "") or observation_text,
                        )
                    )
                    transcript_parts.append(f"[DONE] {tool_input.get('summary', '')}")
                    transcript_entries.append(TranscriptEntry(
                        step=step, url=page.url, action="done",
                        observation=tool_input.get("summary", ""),
                    ))
                    exploration_log.total_steps = step
                    exploration_log.screenshots_taken = tools.screenshot_count

                    # Build structured transcript for synthesis
                    synthesis_transcript = _format_structured_transcript(transcript_entries)
                    # Also save raw transcript for debugging
                    if scan_dir is not None:
                        (scan_dir / "exploration_transcript.txt").write_text(
                            "\n\n".join(transcript_parts)
                        )

                    if browser:
                        await browser.close()
                    else:
                        await context.close()
                    return exploration_log, synthesis_transcript, site_map, tools.screenshot_data

                # Print step BEFORE executing — so the user sees what's about to happen
                target_str = (
                    tool_input.get("url")
                    or tool_input.get("selector")
                    or tool_input.get("text")
                    or tool_input.get("field")
                    or ""
                )
                if on_step:
                    on_step(step, config.max_exploration_steps, tool_name, target_str)

                # Execute the tool
                result = await tools.execute(tool_name, tool_input)

                # Log the action
                action = ExplorationAction(
                    step=step,
                    action=tool_name,
                    target=target_str or None,
                    observation=observation_text,
                    screenshot_path=result.get("path") if result.get("type") == "image" else None,
                    screenshot_url=result.get("url") if result.get("type") == "image" else None,
                )
                exploration_log.actions.append(action)
                observation_text = ""  # consumed; don't repeat on subsequent tools in same turn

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
                    transcript_entries.append(TranscriptEntry(
                        step=step, url=page.url, action="screenshot",
                        observation=observation_text,
                        result_summary="screenshot saved",
                    ))
                else:
                    tool_results.append({
                        "tool_call_id": tc.id,
                        "content": result.get("text", ""),
                    })
                    text_preview = (result.get("text", ""))[:200]
                    # Tag bot-specific failures so the synthesizer can
                    # distinguish them from genuine UX friction.
                    bot_fail = any(
                        marker in text_preview
                        for marker in (
                            "Click failed:",
                            "Type failed:",
                            "No element found",
                            "Timeout",
                            "Ambiguous:",
                        )
                    )
                    tag = "[BOT_LIMITATION] " if bot_fail else ""
                    transcript_parts.append(
                        f"[Step {step}] {tag}{tool_name}({tool_input}) → {text_preview}"
                    )
                    transcript_entries.append(TranscriptEntry(
                        step=step, url=page.url, action=tool_name,
                        target=target_str or None,
                        observation=observation_text,
                        result_summary=text_preview[:150],
                        is_bot_failure=bot_fail,
                    ))

                if step >= config.max_exploration_steps:
                    break

            # Print narration AFTER tools execute — so it reads as observations
            if on_text and pending_observation:
                for text in pending_observation:
                    on_text(text)

            messages.append(llm.format_tool_results(tool_results))

            # Flush state to disk after every turn so crashes are resumable
            if scan_dir is not None:
                (scan_dir / "exploration_transcript.txt").write_text(
                    "\n\n".join(transcript_parts)
                )
                exploration_log.total_steps = step
                exploration_log.screenshots_taken = tools.screenshot_count
                (scan_dir / "exploration_log.json").write_text(
                    exploration_log.model_dump_json(indent=2)
                )

        exploration_log.total_steps = step
        exploration_log.screenshots_taken = tools.screenshot_count

        # Build structured transcript for synthesis
        synthesis_transcript = _format_structured_transcript(transcript_entries)
        # Save raw transcript for debugging
        if scan_dir is not None:
            (scan_dir / "exploration_transcript.txt").write_text(
                "\n\n".join(transcript_parts)
            )

        if browser:
            await browser.close()
        else:
            await context.close()

    return exploration_log, synthesis_transcript, site_map, tools.screenshot_data


async def _strip_extension_overlays(page: Page) -> None:
    """Remove shadow-DOM hosts injected by browser extensions.

    Extensions like Loom, Grammarly, etc. inject custom elements with shadow
    roots that float on top of the page and intercept clicks.  We remove any
    top-level custom element (tag name containing a hyphen) whose shadow root
    is open and that sits in the direct body children — those are almost always
    extension-injected.
    """
    try:
        removed = await page.evaluate("""() => {
            let count = 0;
            document.querySelectorAll('body > *').forEach(el => {
                const tag = el.tagName.toLowerCase();
                if (tag.includes('-') && el.shadowRoot) {
                    el.remove();
                    count++;
                }
            });
            return count;
        }""")
        if removed:
            from rich.console import Console
            Console(stderr=True).print(f"  \u2502  [dim]removed {removed} extension overlay(s)[/dim]")
    except Exception:
        pass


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
