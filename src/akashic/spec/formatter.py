"""Adapt an unstructured product spec into the standard ImplicitSpec template."""

from __future__ import annotations

import json
import logging
import re

from akashic.llm import create_llm_client
from akashic.models import ImplicitSpec
from akashic.spec.synthesizer import _extract_json, _normalize_spec_data

logger = logging.getLogger("akashic.formatter")


FORMATTER_SYSTEM_PROMPT = """\
You are Akashic, a product-alignment auditor. You've been given an existing \
product spec document — it could be a polished PRD, rough bullet points, a \
Notion export, or anything in between. Your job is to reshape it into a \
structured specification using the standard template below.

You are NOT adding information, inventing features, or filling gaps with \
assumptions. If the source document doesn't mention something, leave that \
field as an empty string "". Only extract what is actually stated or strongly implied.

## Spec Schema (fill every field you can from the source document)

### 1. Product Identity
- **jtbd**: Job-to-be-done in Ulwick format: [Minimize/Maximize] + [measurable metric] + \
[object of control] + [contextual qualifier]. This is the MOST IMPORTANT field in the entire spec. \
Read the source document carefully for language about what the product helps users DO — verbs like \
"show", "find", "reduce", "discover", "generate" — and translate into a crisp Ulwick JTBD. \
The direction should be a verb (Minimize/Maximize/Increase/Reduce). The metric should be \
something measurable (time, effort, cost, accuracy, visibility). The object should be specific \
to this product's domain. The context should scope it to the right situation. \
Examples: \
"Minimize the time it takes to discover what a product actually communicates to users" \
"Maximize the accuracy of project status visibility for distributed team leads" \
"Reduce the effort required to triage incoming support tickets across channels" \
Do NOT produce vague JTBDs like "increase understanding of X" — that's not measurable. \
If the source says "show users what their product communicates", translate: what MEASURABLE outcome \
does that serve? (e.g., minimizing time to discover product misalignment).
- **description**: One-sentence description of what this product does
- **anti_goals**: Things this product is explicitly NOT. ONLY include anti-goals that the source \
document explicitly states or that are directly contradicted by stated scope boundaries. \
Do NOT invent anti-goals by imagining what the product "could be but isn't". \
If the source says "UI is a CLI" that does NOT mean "NOT a visual interface" — CLIs are visual. \
If the source gives no anti-goals or scope boundaries, return an empty list and flag it.
- **flags**: Any ⚠ observations about ambiguity or gaps in the source spec's identity section

### 2. Target User
- **role**: Who the product is for (extract from source doc)
- **work_context**: What work environment the product assumes
- **tech_level**: Non-technical / Semi-technical / Technical / Expert
- **domain**: What domain knowledge the product assumes
- **reading_level**: Grade 6-8 / 9-12 / College / Graduate / Domain specialist
- **terms_recognized**: Domain terms a user should know to use this product
- **terms_present**: Specialized terms actually used in the source document
- **flags**: Any ⚠ gaps — e.g. target user not clearly defined

### 3. Value & Information Hierarchy
- **value_prop**: The #1 reason a user comes to this product (as stated in source)
- **per_page**: For each key page/surface explicitly mentioned: `page`, `primary_element`, `user_action`. \
Only include pages the source document actually names. If no pages are described, return an empty list.
- **feature_stack**: Features ordered by stated priority. Each entry: `feature` (string name), \
`prominence` (high/med/low), `clicks_from_home` (integer — count from the user's first interaction, \
not from the system's internal start. If the source doesn't specify, omit the field or use null), \
`kano` (must-have / performance / delighter)
- **color_semantics**: What colors mean (if mentioned in source doc). If not mentioned, return {{}}.
- **flags**: Any ⚠ gaps — e.g. no clear feature prioritization

### 4. Workflows
- **journeys**: Top user journeys mentioned. Per journey: `name`, `steps` (list of strings), `success_state`. \
Extract only journeys the source describes. Do not decompose implementation details into user journey steps — \
internal system behavior (like "bot performs curl") is NOT a user step unless the user initiates or observes it.
- **cog_walkthrough**: If the source doc includes walkthrough analysis, extract it. Each entry: \
`step` (string), `will_try` (Pass/Friction/Fail), `will_notice`, `will_connect`, `will_see_progress`. \
Only include a `reason` field for Friction or Fail ratings. If no walkthrough in source, return [].
- **friction_map**: Step-to-friction mappings if mentioned. Values: zero / acceptable / guided-only. \
If not mentioned, return {{}}.
- **flags**: Any ⚠ gaps — e.g. no user journeys defined

### 5. Onboarding
- **first_minute**: What a new user should understand after one minute
- **time_to_value**: First value moment and how to reach it
- **time_to_value_clicks**: Number of clicks to first value moment. Use null if not specified.
- **assessment**: Onboarding strategy summary
- **flags**: Any ⚠ gaps — e.g. onboarding not addressed in source

### 6. Emotional Register
- **primary_emotion**: Confident / Empowered / Calm / Urgent / Curious / Informed. \
If not mentioned in source, use "".
- **feels_like**: What using this product should feel like
- **does_not_feel_like**: What it should NOT feel like
- **flags**: Any ⚠ gaps — e.g. emotional register not addressed in source

## Output Structure
Return a JSON object with this exact structure (fill all fields you can):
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
    "color_semantics": {{}},
    "flags": ["⚠ ..."]
  }},
  "workflows": {{
    "journeys": [{{"name": "...", "steps": ["..."], "success_state": "..."}}],
    "cog_walkthrough": [],
    "friction_map": {{}},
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
  "sources": [{{"detail": "...", "url": ""}}]
}}
```

## Citations
Every factual claim MUST have inline citation markers referencing the source document. \
Use markers like [1], [2] etc. within string values.

Include a top-level `sources` array. Each source is an object with:
- `detail`: The relevant quote or paraphrase from the source document
- `url`: Leave empty (source is a document, not a web page)

## Rules
- Extract ONLY what the source document states or strongly implies. Do not invent.
- The JTBD field is the single most important output. Spend extra effort making it specific, \
measurable, and in proper Ulwick format. A vague JTBD undermines the entire spec.
- Anti-goals must come from the source. "The source doesn't mention X" is NOT evidence that \
X is an anti-goal. Only include anti-goals the source explicitly rules out or that directly \
contradict stated scope. When in doubt, leave anti_goals empty and flag it.
- Distinguish user actions from system internals. A user journey step is something the user \
does or sees, not something the system does behind the scenes.
- Use the `flags` field in each section for ⚠ warnings about gaps or ambiguity in the source.
- If a section has no relevant information in the source doc, still include it with empty \
string fields ("") and a flag noting the gap. Do NOT use placeholder text like \
"not specified in source document" as field values — use "" for empty fields.
- Be specific — reference actual terms, features, and descriptions from the source.
- Respond with ONLY the raw JSON object. Do NOT wrap in ```json code fences. No markdown, \
no commentary.\
"""


async def format_spec(
    spec_text: str,
    api_key: str,
    model: str,
    base_url: str | None = None,
) -> ImplicitSpec:
    """Reshape unstructured spec text into a structured ImplicitSpec.

    Takes raw text from any format (PRD, bullet points, Notion export, etc.)
    and uses an LLM to extract and structure it into the standard template.
    """
    llm = create_llm_client(api_key=api_key, model=model, base_url=base_url)

    user_text = f"""\
## Source Document

{spec_text}

---

Based on the source document above, produce the structured specification as a JSON object \
matching the schema. Remember: extract only what the document states or strongly implies. \
Flag any gaps where the source is silent."""

    response = await llm.chat(
        model=model,
        max_tokens=4096,
        system=FORMATTER_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_text}],
    )

    raw_text = ""
    for block in response.content:
        if block.type == "text" and block.text:
            raw_text = block.text.strip()
            break

    logger.debug("Formatter raw response (%d chars):\n%s", len(raw_text), raw_text[:2000])

    spec_data = _extract_json(raw_text)
    if spec_data is None:
        logger.warning("Initial JSON extraction failed, asking LLM to fix")
        fix_response = await llm.chat(
            model=model,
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
            f"Could not parse JSON from formatter response. Raw text:\n{raw_text[:500]}"
        )

    logger.debug("Parsed spec_data top-level keys: %s", list(spec_data.keys()))
    _normalize_spec_data(spec_data)
    spec = ImplicitSpec.model_validate(spec_data)

    return spec
