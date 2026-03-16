"""Stage B — Synthesize an implicit spec from exploration data."""

from __future__ import annotations

import base64
import io
import json
import logging
import re
from pathlib import Path

from PIL import Image

from akashic.config import ScanConfig
from akashic.llm import create_llm_client
from akashic.models import ImplicitSpec, SiteMap
from akashic.spec.schema import IMPLICIT_SPEC_SCHEMA

logger = logging.getLogger("akashic.synthesis")

_SYNTHESIS_MAX_DIM = 800


def _downsize_for_synthesis(img_data: dict, max_dim: int = _SYNTHESIS_MAX_DIM) -> dict:
    """Return a copy of img_data with the image resized for synthesis.

    Exploration screenshots are captured at 1568px for the agent to see
    detail, but synthesis only needs overall layout/color — 800px is plenty.
    """
    raw = base64.standard_b64decode(img_data["data"])
    img = Image.open(io.BytesIO(raw))
    w, h = img.size
    if max(w, h) <= max_dim:
        return img_data
    scale = max_dim / max(w, h)
    img = img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return {**img_data, "data": base64.standard_b64encode(buf.getvalue()).decode("ascii")}


SYNTHESIS_SYSTEM_PROMPT = """\
You are Akashic, a product-alignment auditor. You've just finished exploring a \
web application as a specific persona. Your job is to fill in an "implicit spec" — \
what the product *actually communicates* through its UI, information hierarchy, \
workflows, and emotional register.

You are NOT speculating about what the product *should* be. You are reporting \
what a real user would perceive based solely on what they see and experience.

## Persona you explored as
{persona_description}

## Spec Schema (fill every field)

### 1. Product Identity
- **jtbd**: Job-to-be-done in Ulwick format: [direction] + [metric] + [object of control] + [context]. \
Examples: "Minimize the time it takes to triage incoming support tickets across channels", \
"Increase the accuracy of project status visibility for team leads". Be specific to what the UI \
actually emphasizes — not a generic category like "increase productivity".
- **description**: One-sentence description of what this product does
- **anti_goals**: 3-5 things this product is explicitly NOT (infer from UI). Each anti-goal \
should be something a user might EXPECT this product to do, but the UI clearly signals it does \
NOT prioritize. Be specific about what UI evidence shows. Example: "NOT a quick-capture tool — \
no mobile-first input, no quick-add shortcut, every action requires navigating context-heavy sidebar." \
Avoid generic anti-goals like "NOT a simple X".
- **flags**: Any ⚠ observations about unclear identity

### 2. Target User
- **role**: Who the UI seems designed for
- **work_context**: What work environment the UI assumes
- **tech_level**: Non-technical / Semi-technical / Technical / Expert
- **domain**: What domain knowledge the UI assumes
- **reading_level**: Grade 6-8 / 9-12 / College / Graduate / Domain specialist
- **terms_recognized**: Domain terms a user should know to use this product
- **terms_present**: Specialized terms actually found in the UI
- **flags**: Any ⚠ mismatches between assumed and actual user sophistication

### 3. Value & Information Hierarchy
- **value_prop**: The #1 reason a user comes to this product (as communicated by UI)
- **per_page**: For each key page: `page`, `primary_element`, `user_action`
- **feature_stack**: Features ordered by prominence. Each entry: `feature` (string name), \
`prominence` (high/med/low), `clicks_from_home` (integer), `kano` (must-have / performance / delighter)
- **color_semantics**: What colors mean in the UI. If screenshots were provided, reference \
the actual colors you observed — e.g. {{"green": "success/complete status", "blue": "primary action buttons", \
"gray": "disabled/secondary"}}. Describe at least 3 colors and their semantic meaning.
- **flags**: Priority inversions, mismatches between visual weight and importance

### 4. Workflows
- **journeys**: Top 3 user journeys. Per journey: `name`, `steps` (list of strings), `success_state`
- **cog_walkthrough**: A flat list of step evaluations across all journeys. Each entry: \
`step` (string), `will_try` (Pass/Friction/Fail), `will_notice`, `will_connect`, `will_see_progress`. \
Only include a `reason` field for Friction or Fail ratings (1 sentence explaining what you observed). \
Omit `reason` entirely for Pass ratings.
  - **will_try**: Will the user attempt this action? Friction if: no obvious CTA, action requires \
knowledge the page doesn't provide, or user has to guess what to click.
  - **will_notice**: Will the user see the right UI element? Friction if: element is below the fold, \
buried in a menu, competes with other prominent elements, or uses non-standard placement.
  - **will_connect**: Will the user understand this element does what they need? Friction if: \
label is jargon, icon is ambiguous, or the connection between action and goal isn't obvious.
  - **will_see_progress**: After acting, will the user know it worked? Friction if: no feedback, \
page looks the same, success state is unclear, or user lands somewhere unexpected.
  - **Calibration**: Every real product has friction. An all-Pass walkthrough means the analysis \
was too shallow. Look harder — signup forms, navigation choices, first-use confusion, feature \
discoverability, jargon in labels, steps that require prior knowledge. Rate honestly.
  - IMPORTANT: Steps marked [BOT_LIMITATION] in the transcript failed due to automation tooling \
(Playwright click timeouts, element ambiguity, etc.), NOT necessarily real user friction. \
For these steps, do NOT rate them as Friction or Fail unless you have independent evidence \
that a human user would also struggle. If the only evidence is the bot's click failure, rate \
the step as Pass and omit it from the friction_map or note "bot-only" in the reason.
- **friction_map**: A JSON object mapping step name to friction level. Example: `{{"Sign up": "acceptable", "Create project": "guided-only"}}`. Values: zero / acceptable / guided-only
- **flags**: Dead ends, confusing flows, missing affordances

### 5. Onboarding
- **first_minute**: What a new user understands after one minute (1-2 sentences)
- **time_to_value**: First value moment and how to reach it
- **time_to_value_clicks**: Number of clicks to first value moment
- **assessment**: Guided onboarding? Teaches core job? User's language or developer's?
- **flags**: Barriers, jargon, missing guidance

### 6. Emotional Register
- **primary_emotion**: Confident / Empowered / Calm / Urgent / Curious / Informed
- **feels_like**: What using this product feels like — be specific and reference actual UI elements. \
Example: "Like having a dashboard that quietly surfaces what needs attention without demanding action" \
(not generic phrases like "having a powerful tool").
- **does_not_feel_like**: What it explicitly does NOT feel like — contrast with a named competing paradigm. \
Example: "Does not feel like a blank canvas (Google Docs) — every page has structure pre-applied."
- **flags**: Emotional mismatches, anxiety-inducing patterns

## Output Structure
Return a JSON object with this exact structure (fill all fields):
```
{{
  "product_identity": {{
    "jtbd": "...",
    "description": "...",
    "anti_goals": ["NOT ..."],
    "flags": ["⚠ ..."]
  }},
  "target_user": {{
    "role": "...",
    "work_context": "...",
    "tech_level": "...",
    "domain": "...",
    "reading_level": "...",
    "terms_recognized": ["..."],
    "terms_present": ["..."],
    "flags": ["⚠ ..."]
  }},
  "value_hierarchy": {{
    "value_prop": "...",
    "per_page": [{{"page": "...", "primary_element": "...", "user_action": "..."}}],
    "feature_stack": [{{"feature": "...", "prominence": "high", "clicks_from_home": 0, "kano": "must-have"}}],
    "color_semantics": {{"green": "...", "blue": "...", "gray": "..."}},
    "flags": ["⚠ ..."]
  }},
  "workflows": {{
    "journeys": [{{"name": "...", "steps": ["..."], "success_state": "..."}}],
    "cog_walkthrough": [
      {{"step": "Visit homepage", "will_try": "Pass", "will_notice": "Pass", "will_connect": "Pass", "will_see_progress": "Pass"}},
      {{"step": "Find pricing", "will_try": "Friction", "will_notice": "Pass", "will_connect": "Pass", "will_see_progress": "Pass", "reason": "Pricing link is in footer only, not in main navigation"}}
    ],
    "friction_map": {{"Visit homepage": "zero", "Find pricing": "acceptable"}},
    "flags": ["⚠ ..."]
  }},
  "onboarding": {{
    "first_minute": "...",
    "time_to_value": "...",
    "time_to_value_clicks": 0,
    "assessment": "...",
    "flags": ["⚠ ..."]
  }},
  "emotional_register": {{
    "primary_emotion": "...",
    "feels_like": "...",
    "does_not_feel_like": "...",
    "flags": ["⚠ ..."]
  }},
  "sources": [{{"detail": "...", "url": "...", "screenshot": 1}}]
}}
```

## Citations
Every factual claim MUST have inline citation markers referencing your evidence. Use \
academic-style markers like [1], [2] etc. within string values wherever you make a claim.

Include a top-level `sources` array in the JSON. Each source is an object with:
- `detail`: A brief evidence excerpt — what you observed (1 sentence)
- `url`: The page URL where you observed it (if known)
- `screenshot`: (optional) The screenshot number (1, 2, 3...) if one of the provided \
screenshots visually illustrates this source. Only include this field when the screenshot \
adds meaningful visual context — e.g. showing the actual UI layout, color usage, navigation \
hierarchy, or element being discussed. Each screenshot number should appear on at most ONE \
source — pick the source where it's most illustrative.

Example:
```
"jtbd": "Minimize the time it takes to find relevant documentation [1][2]",
"sources": [
  {{"detail": "Homepage hero text says 'Find answers instantly'", "url": "https://example.com", "screenshot": 1}},
  {{"detail": "Search bar is the largest element above the fold", "url": "https://example.com"}}
]
```

Aim for 15-30 sources total. Cite generously — every non-trivial claim should have at least one source. \
Multiple claims can share the same source number. Don't just repeat the main body text in your annotation.

## Rules
- Every observation must be grounded in something you actually saw during exploration.
- Use the `flags` field in each section for ⚠ warnings about misalignment, confusion, or gaps.
- Each flag must be a DISTINCT observation. Do not repeat the same insight across sections. \
If "AI features overshadow basic features" is flagged in Product Identity, do not re-flag it \
in Value Hierarchy, Workflows, and Onboarding — instead flag something different in each.
- Be specific — reference actual page names, button labels, UI elements.
- If you couldn't observe something, say so honestly rather than fabricating.
- Respond with ONLY the raw JSON object. Do NOT wrap in ```json code fences. No markdown, no commentary.\
"""


def _format_site_map(site_map: SiteMap) -> str:
    """Format recon data as context for the synthesis prompt."""
    lines = [f"Root URL: {site_map.root_url}", f"Pages discovered: {len(site_map.pages)}", ""]
    for page in site_map.pages[:30]:
        lines.append(f"─ {page.url}")
        if page.title:
            lines.append(f"  Title: {page.title}")
        if page.meta_description:
            lines.append(f"  Meta: {page.meta_description}")
        if page.headings:
            lines.append(f"  Headings: {', '.join(page.headings[:5])}")
        if page.button_labels:
            lines.append(f"  Buttons: {', '.join(page.button_labels[:5])}")
        if page.nav_links:
            lines.append(f"  Nav: {', '.join(page.nav_links[:8])}")
        lines.append("")
    return "\n".join(lines)


async def synthesize_spec(
    config: ScanConfig,
    site_map: SiteMap,
    exploration_transcript: str,
    screenshots_dir: Path,
    screenshot_data: list[dict] | None = None,
) -> tuple[ImplicitSpec, list[str]]:
    """Make a single LLM call to synthesize the implicit spec from exploration data."""
    llm = create_llm_client(
        api_key=config.llm_api_key,
        model=config.llm_model,
        base_url=config.llm_base_url,
    )

    system = SYNTHESIS_SYSTEM_PROMPT.format(
        persona_description=config.persona_description,
    )

    user_text = f"""\
## Site Map (from HTTP recon)
{_format_site_map(site_map)}

## Exploration Transcript
{exploration_transcript}

Based on the site map and your exploration transcript above, produce the implicit spec as a JSON object \
matching the schema. Remember: report only what the UI actually communicates, not what you think it should be."""

    # Build multimodal user message with screenshots if available
    screenshot_paths: list[str] = []  # ordered list of paths for screenshots sent to LLM
    if screenshot_data:
        user_content: list[dict] = []
        # Include up to 5 screenshots as image blocks
        for i, img_data_orig in enumerate(screenshot_data[:5]):
            img_data = _downsize_for_synthesis(img_data_orig)
            path = img_data_orig.get("_path", "")
            screenshot_paths.append(path)
            # Build image source without internal fields
            source = {k: v for k, v in img_data.items() if not k.startswith("_")}
            user_content.append({
                "type": "image",
                "source": source,
            })
            label = Path(path).stem.replace("_", " ") if path else f"Screenshot {i + 1}"
            user_content.append({
                "type": "text",
                "text": f"[Screenshot {i + 1}: {label}]",
            })
        user_content.append({"type": "text", "text": user_text})
    else:
        user_content = user_text  # type: ignore[assignment]

    response = await llm.chat(
        model=config.llm_model,
        max_tokens=4096,
        system=system,
        messages=[{"role": "user", "content": user_content}],
    )

    # Extract JSON from the first text block
    raw_text = ""
    for block in response.content:
        if block.type == "text" and block.text:
            raw_text = block.text.strip()
            break

    logger.debug("Synthesis raw response (%d chars):\n%s", len(raw_text), raw_text[:2000])

    # Always save raw synthesis response for debugging
    raw_response_path = screenshots_dir.parent / "synthesis_raw_response.txt"
    raw_response_path.write_text(raw_text)

    spec_data = _extract_json(raw_text)
    if spec_data is None:
        logger.warning("Initial JSON extraction failed, asking LLM to fix")
        # Ask the model to fix its own output (text-only to save tokens)
        fix_response = await llm.chat(
            model=config.llm_model,
            max_tokens=4096,
            system="Return only a valid JSON object. No markdown, no commentary, no code fences.",
            messages=[
                {"role": "user", "content": user_text},
                {"role": "assistant", "content": raw_text},
                {
                    "role": "user",
                    "content": (
                        "Your response was not valid JSON. Return ONLY the JSON object, "
                        "nothing else. Ensure all string values have properly escaped quotes "
                        "and no trailing commas."
                    ),
                },
            ],
        )
        raw_text = ""
        for block in fix_response.content:
            if block.type == "text" and block.text:
                raw_text = block.text.strip()
                break
        logger.debug("Fix attempt raw response (%d chars):\n%s", len(raw_text), raw_text[:2000])
        spec_data = _extract_json(raw_text)

    if spec_data is None:
        raise ValueError(
            f"Could not parse JSON from synthesis response. Raw text:\n{raw_text[:500]}"
        )

    logger.debug("Parsed spec_data top-level keys: %s", list(spec_data.keys()))
    _normalize_spec_data(spec_data)
    spec = ImplicitSpec.model_validate(spec_data)

    # Sanity check: if the spec is completely empty, something went wrong
    if not spec.product_identity.jtbd and not spec.product_identity.description and not spec.target_user.role:
        logger.warning("Spec is empty after parsing. spec_data keys: %s", list(spec_data.keys()))
        # Save raw response for debugging
        raise ValueError(
            f"Synthesis produced an empty spec. The LLM response did not match the expected schema.\n"
            f"Top-level keys in parsed JSON: {list(spec_data.keys())}\n"
            f"Raw response (first 1000 chars):\n{raw_text[:1000]}"
        )

    return spec, screenshot_paths


def _normalize_spec_data(data: dict) -> None:
    """Fix common LLM field-naming drift so Pydantic validation succeeds."""

    # Re-nest flat keys: LLM sometimes returns keys like "jtbd", "role" at the
    # top level instead of nesting under "product_identity", "target_user", etc.
    _SECTION_KEYS = {
        "product_identity": {"jtbd", "description", "anti_goals"},
        "target_user": {
            "role", "work_context", "tech_level", "domain",
            "reading_level", "terms_recognized", "terms_present",
        },
        "value_hierarchy": {
            "value_prop", "per_page", "feature_stack", "color_semantics",
        },
        "workflows": {"journeys", "cog_walkthrough", "friction_map"},
        "onboarding": {
            "first_minute", "time_to_value", "time_to_value_clicks", "assessment",
        },
        "emotional_register": {
            "primary_emotion", "feels_like", "does_not_feel_like",
        },
    }
    # Detect flat layout: if any well-known leaf key is at the top level
    all_leaf_keys = {k for keys in _SECTION_KEYS.values() for k in keys}
    if all_leaf_keys & data.keys():
        for section, keys in _SECTION_KEYS.items():
            section_dict = data.setdefault(section, {})
            if not isinstance(section_dict, dict):
                section_dict = {}
                data[section] = section_dict
            for key in keys:
                if key in data:
                    section_dict.setdefault(key, data.pop(key))
        # Distribute flags groups to their sections in order.
        # _merge_duplicate_keys stores each "flags" array as a separate
        # entry so we can assign them 1:1 to sections by position.
        flags_groups = data.pop("_flags_groups", [])
        sections = list(_SECTION_KEYS.keys())
        for i, group in enumerate(flags_groups):
            if i < len(sections):
                data.setdefault(sections[i], {}).setdefault("flags", group)
        # If a single "flags" key survived (non-list or already-nested input)
        if "flags" in data and isinstance(data["flags"], list):
            data.setdefault("product_identity", {}).setdefault("flags", data.pop("flags"))

    # feature_stack: LLM sometimes uses "name" instead of "feature"
    vh = data.get("value_hierarchy", {})
    for entry in vh.get("feature_stack", []):
        if "name" in entry and "feature" not in entry:
            entry["feature"] = entry.pop("name")

    # color_semantics: LLM sometimes returns a string instead of dict
    if not isinstance(vh.get("color_semantics", {}), dict):
        vh["color_semantics"] = {}

    # friction_map: LLM sometimes returns a list of {step, friction} instead of dict
    wf = data.get("workflows", {})
    fm = wf.get("friction_map")
    if isinstance(fm, list):
        wf["friction_map"] = {
            entry["step"]: entry.get("friction", "")
            for entry in fm
            if isinstance(entry, dict) and "step" in entry
        }

    # cog_walkthrough: LLM sometimes returns a dict keyed by journey name
    cw = wf.get("cog_walkthrough")
    if isinstance(cw, dict):
        flat: list[dict] = []
        for steps in cw.values():
            if isinstance(steps, list):
                flat.extend(steps)
            elif isinstance(steps, dict):
                flat.append(steps)
        wf["cog_walkthrough"] = flat

    # cog_walkthrough: strip empty "reason" fields on Pass ratings
    if isinstance(wf.get("cog_walkthrough"), list):
        for entry in wf["cog_walkthrough"]:
            if isinstance(entry, dict) and entry.get("reason") == "":
                del entry["reason"]

    # sources: LLM may use "quote"/"excerpt"/"evidence" instead of "detail"
    sources = data.get("sources")
    if isinstance(sources, list):
        for entry in sources:
            if isinstance(entry, dict) and "detail" not in entry:
                for alt in ("quote", "excerpt", "evidence", "description", "text"):
                    if alt in entry:
                        entry["detail"] = entry.pop(alt)
                        break


def _extract_json(text: str) -> dict | None:
    """Extract a JSON object from text, handling code fences and leading/trailing prose."""
    if not text:
        return None

    # Strip markdown code fences
    fenced = re.search(r"```(?:json)?\s*\n([\s\S]*?)\n```", text)
    if fenced:
        text = fenced.group(1).strip()

    # Find the outermost {...} block
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    end = -1
    for i in range(start, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                end = i
                break
    if end == -1:
        return None

    candidate = text[start : end + 1]
    try:
        return json.loads(candidate, object_pairs_hook=_merge_duplicate_keys)
    except json.JSONDecodeError:
        return None


def _merge_duplicate_keys(pairs: list[tuple[str, object]]) -> dict:
    """JSON object_pairs_hook that keeps duplicate "flags" arrays separate.

    When the LLM returns flat JSON with one "flags" per section, standard
    json.loads keeps only the last value. This hook stores each flags array
    as a separate entry in a list under "_flags_groups" so they can be
    distributed to the correct sections later. Non-list duplicates keep
    the last value (standard JSON behavior).

    When there is only a single "flags" key (properly nested JSON), keep it
    as-is so sections retain their flags.
    """
    result: dict = {}
    flags_count = sum(1 for k, v in pairs if k == "flags" and isinstance(v, list))
    for key, value in pairs:
        if key == "flags" and isinstance(value, list) and flags_count > 1:
            result.setdefault("_flags_groups", []).append(value)
            continue
        result[key] = value
    return result
