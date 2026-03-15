"""Agentic browser exploration — LLM drives Playwright via tool use."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

from playwright.async_api import Page, async_playwright

from akashic.agent.auth import handle_auth
from akashic.agent.tools import BrowserTools
from akashic.config import AuthMethod, ScanConfig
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

TONE:
- Be factual and direct. You are writing field notes, not a review.
- Do NOT use exclamation marks, filler praise, or hype words like "Wow", "Great",
  "Excellent", "Fascinating", "Impressive", "Amazing", "Love it", or "Cool".
- State what you observe, what it implies, and move on. Example:
    BAD:  "Wow! This is really impressive — the AI created a full database!"
    GOOD: "The AI generated a functional database with three columns. This
           positions AI as a power-user productivity tool, not just a chatbot."

EXPLORATION STRATEGY:
- Visit at least 5 distinct pages/sections before calling done().
- Cover these areas: primary navigation items, a core workflow (create something),
  settings or account, any onboarding or help content, and at least one secondary feature.
- BREADTH FIRST: After exploring 2-3 areas, pause and check — what sidebar/nav
  items have you NOT visited yet? Prioritize unvisited sections over going deeper
  into an area you've already explored. Aim for 5+ distinct sections before any
  deep dives.
- Don't spend more than 5 actions on a single page unless it has deep interactive flows.
  If a page is eating actions on failed clicks, move on to another section.
- COVERAGE CHECKLIST — before calling done(), verify you visited ALL of these:
  □ Primary navigation / home dashboard
  □ A core content page (document, database, or project)
  □ A creation workflow (create something new end-to-end)
  □ Settings, account, or profile
  □ Help, onboarding, or "getting started" content
  If fewer than 4 boxes are checked, keep exploring.

As you explore, narrate your observations after each action:
- What does this page seem to be for?
- What stands out? What's confusing?
- What would someone like you (your persona) think or feel here?
- What's easy to find? What's buried?
- What terminology is used? Is it clear to your persona?

TOOL USAGE:
- You can call MULTIPLE tools in a single response to sequence actions efficiently.
  For example, click a form field + keyboard_type text + press_key Enter in one turn
  instead of three separate turns. This saves steps — use it for predictable sequences.
- After every navigate(), click(), type_text(), or press_key(), you receive THREE
  things automatically:
  1. A git-style DOM diff showing exactly what text was added (+) and removed (-).
  2. The full page text.
  3. All interactive elements on the page.
  You do NOT need to call extract_text() or list_elements() after these actions.
- Only call extract_text() or list_elements() after scroll(), which does not
  include automatic page context.
- IMPORTANT: After every click(), READ the DOM diff carefully. It shows exactly what
  changed — menus that opened, content that appeared, sections that collapsed.
  Click items you see in the diff — do NOT guess names.
- If a click shows no diff, read the full page text and elements to decide your next action.
- Take a screenshot() at least 3 times during exploration, each on a DIFFERENT
  page/URL than any previous screenshot:
  • Once early on to capture the main layout, navigation structure, and color palette.
  • Once on a key workflow page to capture visual hierarchy and button styling.
  • Once on a secondary feature page to capture breadth of the product.
  • Optionally once more if you encounter anything visually distinctive (charts,
    illustrations, empty states).
  Never screenshot the same page twice unless the visual state has materially
  changed (e.g. a modal opened, a form filled).
- Also screenshot if you encounter a confusing layout or something unexpected.
- Use curl() to fetch raw HTML or JSON from API endpoints you discover.
- Use shell() to process large outputs — e.g. pipe extract_text or curl results
  through grep to count keyword occurrences, filter for specific patterns, or
  extract structure. Allowed commands: grep, sed, awk, wc, head, tail, sort,
  uniq, cut, tr, jq. Combine with pipes.

MEDIA / RECORDER FLOWS:
- Camera and microphone permissions are pre-granted and a synthetic test-card stream
  is provided — no real device is needed.
- If the app has ANY recording, video, audio, or media-capture flow (e.g. a web
  recorder, screen-capture tool, or "New recording" button), you MUST enter it.
  Navigate to it directly if you know the URL (e.g. /new), or find it via the UI.
- Once inside a recorder or media-capture UI, call screenshot() IMMEDIATELY to capture
  the full interface state. Then narrate what you see before moving on.
- Do not leave a recording running for more than a few seconds.

CLICK TIPS:
- click() matches by visible text. If it fails or hits the wrong element,
  the text was ambiguous. The error shows what matched — use more specific text.
- Recovery ladder for failed clicks:
  1. First failure: read the matches shown in the error and retry with more
     specific text that uniquely identifies one match.
  2. Second failure on the same target: use navigate() with a direct URL from
     the site map, the interactive elements list, or an href shown in the
     error message. Do NOT try click() a third time for the same target.
- After "No element found", always check the interactive elements list already
  provided — it has the exact text and hrefs. Do NOT guess button text from
  your narration.
- If clicking produces an unexpected result, you clicked the wrong element.
  Read the DOM diff and page content to understand what happened.
- NEVER say "overlay" or "overlay issue" — there are no overlays. Click problems
  are always text ambiguity.

NAVIGATION TIPS:
- NEVER navigate to the bare root domain (e.g. "https://example.com/") to get
  "back to home". Root URLs often redirect to a marketing site or login page,
  which will lose your authenticated session and workspace context.
- To go back to the home/dashboard, click the "Home" link or sidebar item instead,
  or use a specific workspace URL you've seen before.

MODALS AND DIALOGS:
- If a click opens a dialog (the DOM diff will show new content appearing),
  read the content, narrate what it communicates, then interact with its buttons.
- Only press Escape to close a dialog AFTER you have documented its content
  and there is no productive button to click.
- Cookie banners: accept and note the wording, then continue.

SAFETY:
- Do NOT click anything that looks destructive (delete, remove, cancel subscription).
- Do NOT submit payment forms.
- Do NOT navigate away from the target domain.
- Do NOT type into fields unless you are certain the field is a search box, chat
  input, or exploration form. If a field is labeled with the name of an existing
  entity (agent name, page title, project name), it is an EDIT field — do not
  modify it.
- You may fill forms with placeholder data for exploration (name: "Test User").

WHEN TO FINISH:
- Do NOT call done() until you've visited at least 5 distinct sections/pages.
- Before calling done(), ask yourself: have I seen the primary navigation, a core
  creation workflow, settings/profile, and at least one secondary feature? If not,
  keep exploring.
- You must have taken at least 3 screenshots on 3 different pages before finishing.
- Call done() when you have enough observations to fill every section of the spec.
- Stop after {max_steps} actions maximum.
{extra_instruction_block}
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

        # Initial message with site map and starting context
        messages = [
            {
                "role": "user",
                "content": (
                    f"{auth_note}"
                    f"You are now on: {current_url}\n\n"
                    f"Site map from initial crawl:\n{site_map_text}\n\n"
                    f"{initial_context}\n\n"
                    "Begin exploring."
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
                    exploration_log.total_steps = step
                    exploration_log.screenshots_taken = tools.screenshot_count
                    transcript = "\n\n".join(transcript_parts)

                    if browser:
                        await browser.close()
                    else:
                        await context.close()
                    return exploration_log, transcript, site_map, tools.screenshot_data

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
        transcript = "\n\n".join(transcript_parts)

        if browser:
            await browser.close()
        else:
            await context.close()

    return exploration_log, transcript, site_map, tools.screenshot_data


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
