"""Diff two specs (intended vs implicit) — holistic LLM analysis with full context."""

from __future__ import annotations

import json
import logging
import re

from pydantic import BaseModel

from akashic.llm import create_llm_client
from akashic.models import FieldDiff, ImplicitSpec, SectionDiff, SpecDiff

logger = logging.getLogger("akashic.differ")

_HOLISTIC_DIFF_PROMPT = """\
You are a product-alignment auditor. You are comparing a SPECIFICATION (what \
the team planned) against REALITY (what the product actually communicates to \
users who visit it).

You have BOTH complete documents as context. A structural pre-pass has flagged \
fields that need your assessment. For each field you'll see:
- The field key (e.g., "product_identity.jtbd")
- The pre-pass status (drift, missing_intended, missing_implicit)
- The specification and reality values for that specific field

YOUR JOB: assess each field using the FULL CONTEXT of both documents — not \
just the isolated field values. This is critical:
- A field marked "missing_implicit" in one section may be covered in a \
different section of the product reality. If so, mark it "aligned" with a note.
- A field marked "missing_intended" may be implied by another part of the \
specification. If so, mark it "aligned" or "minor_drift."
- A "drift" field may actually be aligned once you see the bigger picture.

For each field, return a JSON object:
- **key**: exactly as provided
- **status**: one of:
  - "aligned" — same meaning, covered adequately (possibly in a different section)
  - "minor_drift" — core intent preserved but a genuine nuance gap exists
  - "major_drift" — genuine contradiction: the product actively communicates \
something that conflicts with the specification
  - "missing_intended" — the product surfaces something genuinely not in \
the specification anywhere (new information)
  - "missing_implicit" — the specification expects something the product \
truly fails to communicate anywhere
- **note**: 15 words MAX. One sharp phrase explaining the key difference. \
Use "spec" and "product" (never "intended" or "implicit").

Return a JSON array. Example:
```
[
  {{"key": "product_identity.jtbd", "status": "aligned", "note": "Same privacy goal; spec says 'complexity,' product says 'time.'"}},
  {{"key": "target_user.work_context", "status": "minor_drift", "note": "Spec uses org types; product uses needs instead."}}
]
```

Calibration rules:
- **Angle ≠ conflict.** Different framings of the same truth (e.g., privacy as \
ethics vs. privacy as product constraint) = "aligned" or at most "minor_drift."
- **More coverage ≠ drift.** The product showing more pages, features, or \
journeys than the spec anticipated is not misalignment — the spec was \
simply incomplete. Only flag drift where the product CONTRADICTS the spec.
- **Cross-reference sections.** Before confirming "missing," check whether the \
content appears ANYWHERE in the other document under a different section or field.
- **Reserve major_drift for genuine contradiction.** The product says X when the \
spec says NOT-X, or the spec's PRIMARY claim is absent from the entire product.
- **For list fields** (anti_goals, feature_stack, journeys, etc.), assess whether \
the lists are in TENSION, not just whether they cover different ground.
- **Onboarding / demo ≠ the product.** The product reality may have been captured \
from a fresh or demo account, so it may emphasize onboarding wizards, tutorials, \
demo data, and trial signup flows. These are transient first-run experiences, \
NOT the product's steady-state behavior. Do NOT penalize alignment scores \
because the product emphasizes demos, trials, or getting-started flows that the \
spec doesn't mention — the spec describes the core product, not the acquisition \
funnel. Only flag genuine drift where the product's *core* value or positioning \
contradicts the spec.
- Respond with ONLY the raw JSON array. No markdown fences, no commentary.

AFTER the field assessments, append exactly 6 additional entries — one per \
section — with a numeric alignment score from 0 to 4:
  4 = Perfect alignment — spec and product match in meaning and emphasis
  3 = Aligned in intent, minor execution gap — same goals but small nuances \
      missing or differently expressed
  2 = Moderate drift — core intent partially preserved but notable gaps in \
      execution or emphasis
  1 = Significant drift — major gaps in both intent and execution; product \
      communicates substantially different things
  0 = Misaligned — product actively contradicts or ignores the specification

Use this format for each section score entry:
{{"key": "product_identity._score", "score": 3, "note": "Core positioning aligns; spec is ethics-driven, product is feature-driven."}}

The 6 keys must be: product_identity._score, target_user._score, \
value_hierarchy._score, workflows._score, onboarding._score, \
emotional_register._score.

FINALLY, append two more entries:

1. A **headline** — 15 words MAX. One punchy sentence that interprets the \
overall alignment. Don't restate the score; surface the most interesting \
tension or insight. Example: "Ships what it promises, but leads with privacy \
over simplicity."
Format: {{"key": "_headline", "text": "..."}}

2. A **tldr** — 3 to 5 bullet points. Each bullet is 10 words MAX. \
Summarize the most notable findings, tensions, or gaps. Focus on the \
"so what" — what's interesting, surprising, or actionable. \
Example bullets: "Spec says simplicity; product leads with privacy." or \
"Onboarding flow not mentioned in spec at all."
Format: {{"key": "_tldr", "items": ["...", "...", "..."]}}\
"""


def _is_empty(value: str | int | list | dict | None) -> bool:
    """Check if a field value is effectively empty."""
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


def _diff_field(
    intended: str | int | list | dict | None,
    implicit: str | int | list | dict | None,
) -> FieldDiff:
    """Compare a single field between intended and implicit specs."""
    i_empty = _is_empty(intended)
    m_empty = _is_empty(implicit)

    if i_empty and m_empty:
        status = "both_empty"
    elif i_empty and not m_empty:
        status = "missing_intended"
    elif not i_empty and m_empty:
        status = "missing_implicit"
    elif intended == implicit:
        status = "aligned"
    else:
        status = "drift"

    return FieldDiff(intended=intended, implicit=implicit, status=status)


# Fields where the LLM picks a non-deterministic sample, so diffing the
# exact values is meaningless.  We still include them in the output (so the
# user can see both lists) but force the status to "skipped".
_SKIP_DIFF_FIELDS = {"terms_recognized", "terms_present"}


def _diff_section(intended: BaseModel, implicit: BaseModel) -> SectionDiff:
    """Diff two matching spec sections field-by-field.

    Walks every field on the intended section model. Skips 'flags' (handled
    separately as its own FieldDiff on SectionDiff).
    """
    fields: dict[str, FieldDiff] = {}

    for name in type(intended).model_fields:
        if name == "flags":
            continue
        i_val = getattr(intended, name)
        m_val = getattr(implicit, name)

        # For lists of Pydantic models, serialize to dicts for comparison
        if isinstance(i_val, list) and i_val and isinstance(i_val[0], BaseModel):
            i_val = [item.model_dump() for item in i_val]
        if isinstance(m_val, list) and m_val and isinstance(m_val[0], BaseModel):
            m_val = [item.model_dump() for item in m_val]

        if name in _SKIP_DIFF_FIELDS:
            fields[name] = FieldDiff(
                intended=i_val, implicit=m_val, status="skipped",
                note="Non-deterministic sample — diffing exact terms is not meaningful",
            )
        else:
            fields[name] = _diff_field(i_val, m_val)

    # Flags are observational warnings each agent raises about its own
    # confidence — not spec content.  Include both sides but skip diffing.
    flags_diff = FieldDiff(
        intended=getattr(intended, "flags", []),
        implicit=getattr(implicit, "flags", []),
        status="skipped",
        note="Flags are per-agent observations, not spec content",
    )

    return SectionDiff(fields=fields, flags=flags_diff)


def diff_specs(intended: ImplicitSpec, implicit: ImplicitSpec) -> SpecDiff:
    """Produce a structural diff between intended and implicit specs.

    The output mirrors the ImplicitSpec shape: each section contains a
    FieldDiff for every leaf field, with a status indicating alignment.

    Statuses after structural pre-pass:
        aligned          — both present and identical
        drift            — both present but different (needs LLM analysis)
        missing_intended — implicit has it, intended spec doesn't mention it
        missing_implicit — intended spec expects it, implicit doesn't show it
        both_empty       — neither spec addresses this field
        skipped          — non-deterministic field, not meaningful to diff

    After holistic LLM analysis, non-trivial fields are refined with
    cross-section context to: aligned, minor_drift, major_drift,
    missing_intended, or missing_implicit.
    """
    return SpecDiff(
        product_identity=_diff_section(intended.product_identity, implicit.product_identity),
        target_user=_diff_section(intended.target_user, implicit.target_user),
        value_hierarchy=_diff_section(intended.value_hierarchy, implicit.value_hierarchy),
        workflows=_diff_section(intended.workflows, implicit.workflows),
        onboarding=_diff_section(intended.onboarding, implicit.onboarding),
        emotional_register=_diff_section(intended.emotional_register, implicit.emotional_register),
    )


_TRIVIAL_STATUSES = {"aligned", "both_empty", "skipped", ""}


def _collect_nontrivial_fields(diff: SpecDiff) -> list[tuple[str, FieldDiff]]:
    """Collect all fields that need LLM assessment (non-trivial status)."""
    fields: list[tuple[str, FieldDiff]] = []
    for section_name in ("product_identity", "target_user", "value_hierarchy",
                         "workflows", "onboarding", "emotional_register"):
        section: SectionDiff = getattr(diff, section_name)
        for field_name, fd in section.fields.items():
            if fd.status not in _TRIVIAL_STATUSES:
                fields.append((f"{section_name}.{field_name}", fd))
        if section.flags.status not in _TRIVIAL_STATUSES:
            fields.append((f"{section_name}.flags", section.flags))
    return fields


def _format_value(value: str | int | list | dict | None) -> str:
    """Format a field value for the LLM prompt."""
    if isinstance(value, (list, dict)):
        return json.dumps(value, indent=2)
    return str(value) if value is not None else ""


async def analyze_diff(
    diff: SpecDiff,
    intended: ImplicitSpec,
    implicit: ImplicitSpec,
    api_key: str,
    model: str,
    base_url: str | None = None,
) -> SpecDiff:
    """Holistic LLM analysis of a spec diff with full context of both specs.

    Sends both complete specs plus all non-trivial fields to the LLM in one
    call. The LLM cross-references sections to avoid false positives (e.g.,
    content that appears in a different section is not flagged as missing).

    Mutates the diff in place and returns it.
    """
    nontrivial = _collect_nontrivial_fields(diff)
    if not nontrivial:
        return diff

    llm = create_llm_client(api_key=api_key, model=model, base_url=base_url)

    # Build the user prompt with both full specs + flagged fields
    intended_json = intended.model_dump_json(indent=2)
    implicit_json = implicit.model_dump_json(indent=2)

    field_lines = []
    for key, fd in nontrivial:
        field_lines.append(f"### {key}")
        field_lines.append(f"**Pre-pass status:** {fd.status}")
        field_lines.append(f"**Specification:** {_format_value(fd.intended)}")
        field_lines.append(f"**Reality:** {_format_value(fd.implicit)}")
        field_lines.append("")

    user_text = f"""\
## Full Specification
{intended_json}

## Full Product Reality
{implicit_json}

## Fields Requiring Assessment

The structural pre-pass flagged these fields. Assess each one using the \
full context of both specs above. Cross-reference across sections before \
confirming any "missing" or "drift" status.

{chr(10).join(field_lines)}

Return a JSON array with one entry per field."""

    response = await llm.chat(
        model=model,
        max_tokens=4096,
        system=_HOLISTIC_DIFF_PROMPT,
        messages=[{"role": "user", "content": user_text}],
    )

    raw_text = ""
    for block in response.content:
        if block.type == "text" and block.text:
            raw_text = block.text.strip()
            break

    logger.debug("Holistic diff response (%d chars):\n%s", len(raw_text), raw_text[:2000])

    # Parse the JSON array
    analyses = _extract_json_array(raw_text)
    if analyses is None:
        logger.warning("Could not parse diff analysis response, leaving pre-pass statuses")
        return diff

    # Build a lookup from key → analysis
    analysis_map: dict[str, dict] = {}
    for entry in analyses:
        if isinstance(entry, dict) and "key" in entry:
            analysis_map[entry["key"]] = entry

    # Apply results back to the diff
    valid_statuses = {"aligned", "minor_drift", "major_drift",
                      "missing_intended", "missing_implicit"}
    for key, fd in nontrivial:
        if key in analysis_map:
            a = analysis_map[key]
            status = a.get("status", fd.status)
            if status in valid_statuses:
                fd.status = status
            fd.note = a.get("note", "")

    # Apply section scores
    section_names = ("product_identity", "target_user", "value_hierarchy",
                     "workflows", "onboarding", "emotional_register")
    for section_name in section_names:
        score_key = f"{section_name}._score"
        if score_key in analysis_map:
            entry = analysis_map[score_key]
            score = entry.get("score")
            if isinstance(score, (int, float)) and 0 <= score <= 4:
                section: SectionDiff = getattr(diff, section_name)
                section.score = int(score)
                # Store the score note on the flags field if present
                note = entry.get("note", "")
                if note and not section.flags.note:
                    section.flags.note = note

    # Apply headline and TL;DR
    if "_headline" in analysis_map:
        diff.headline = analysis_map["_headline"].get("text", "")
    if "_tldr" in analysis_map:
        items = analysis_map["_tldr"].get("items", [])
        if isinstance(items, list):
            diff.tldr = [str(i) for i in items]

    return diff


# Keep old name as alias for backwards compatibility in tests/callers
async def analyze_drift(
    diff: SpecDiff,
    api_key: str,
    model: str,
    base_url: str | None = None,
    *,
    intended: ImplicitSpec | None = None,
    implicit: ImplicitSpec | None = None,
) -> SpecDiff:
    """Backwards-compatible wrapper. Prefers analyze_diff when specs provided."""
    if intended is not None and implicit is not None:
        return await analyze_diff(diff, intended, implicit, api_key, model, base_url)
    # Fallback: no full specs, just do field-level (legacy behavior)
    from akashic.spec.differ import _collect_nontrivial_fields
    nontrivial = _collect_nontrivial_fields(diff)
    if not nontrivial:
        return diff
    # Can't do holistic without specs, leave as-is
    logger.warning("analyze_drift called without full specs — skipping LLM analysis")
    return diff


def _extract_json_array(text: str) -> list[dict] | None:
    """Extract a JSON array from text, handling code fences and prose."""
    if not text:
        return None

    # Strip markdown code fences
    fenced = re.search(r"```(?:json)?\s*\n([\s\S]*?)\n```", text)
    if fenced:
        text = fenced.group(1).strip()

    # Find the outermost [...] block
    start = text.find("[")
    if start == -1:
        return None
    depth = 0
    end = -1
    for i in range(start, len(text)):
        if text[i] == "[":
            depth += 1
        elif text[i] == "]":
            depth -= 1
            if depth == 0:
                end = i
                break
    if end == -1:
        return None

    try:
        result = json.loads(text[start:end + 1])
        if isinstance(result, list):
            return result
        return None
    except json.JSONDecodeError:
        return None
