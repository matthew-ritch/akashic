"""Stage B — Synthesize an implicit spec from exploration data."""

from __future__ import annotations

import json
from pathlib import Path

from akashic.config import ScanConfig
from akashic.llm import create_llm_client
from akashic.models import ImplicitSpec, SiteMap
from akashic.spec.schema import IMPLICIT_SPEC_SCHEMA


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
- **jtbd**: Job-to-be-done in Ulwick format: [direction] + [metric] + [object of control] + [context]
- **description**: One-sentence description of what this product does
- **anti_goals**: 3-5 things this product is explicitly NOT (infer from UI)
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
- **per_page**: For each key page: page name, most prominent element, intended user action
- **feature_stack**: Features ordered by prominence. Per feature: name, prominence (high/med/low), \
clicks from home, Kano category (must-have / performance / delighter)
- **color_semantics**: What colors mean (e.g. {{"green": "normal", "red": "alert"}})
- **flags**: Priority inversions, mismatches between visual weight and importance

### 4. Workflows
- **journeys**: Top 3 user journeys. Per journey: name, steps, success state
- **cog_walkthrough**: Per step in each journey: will user try the right thing (Pass/Friction/Fail), \
will they notice the right control, will they connect control to effect, will they see progress
- **friction_map**: Per step: friction level (zero / acceptable / guided-only)
- **flags**: Dead ends, confusing flows, missing affordances

### 5. Onboarding
- **first_minute**: What a new user understands after one minute (1-2 sentences)
- **time_to_value**: First value moment and how to reach it
- **time_to_value_clicks**: Number of clicks to first value moment
- **assessment**: Guided onboarding? Teaches core job? User's language or developer's?
- **flags**: Barriers, jargon, missing guidance

### 6. Emotional Register
- **primary_emotion**: Confident / Empowered / Calm / Urgent / Curious / Informed
- **feels_like**: What using this product feels like
- **does_not_feel_like**: What it explicitly does NOT feel like
- **flags**: Emotional mismatches, anxiety-inducing patterns

## Rules
- Every observation must be grounded in something you actually saw during exploration.
- Use the `flags` field in each section for ⚠ warnings about misalignment, confusion, or gaps.
- Be specific — reference actual page names, button labels, UI elements.
- If you couldn't observe something, say so honestly rather than fabricating.
- Respond with ONLY the JSON object matching the schema. No markdown, no commentary.\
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
) -> ImplicitSpec:
    """Make a single LLM call to synthesize the implicit spec from exploration data."""
    llm = create_llm_client(
        api_key=config.llm_api_key,
        model=config.llm_model,
        base_url=config.llm_base_url,
    )

    system = SYNTHESIS_SYSTEM_PROMPT.format(
        persona_description=config.persona_description,
    )

    user_content = f"""\
## Site Map (from HTTP recon)
{_format_site_map(site_map)}

## Exploration Transcript
{exploration_transcript}

Based on the site map and your exploration transcript above, produce the implicit spec as a JSON object \
matching the schema. Remember: report only what the UI actually communicates, not what you think it should be."""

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

    # Handle potential markdown code fences
    if raw_text.startswith("```"):
        # Strip ```json ... ``` wrapper
        lines = raw_text.split("\n")
        raw_text = "\n".join(lines[1:-1]).strip()

    spec_data = json.loads(raw_text)
    return ImplicitSpec.model_validate(spec_data)
