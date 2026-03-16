"""Diff two specs (intended vs implicit) field-by-field, same shape as the specs."""

from __future__ import annotations

import json
import logging
import re

from pydantic import BaseModel

from akashic.llm import create_llm_client
from akashic.models import FieldDiff, ImplicitSpec, SectionDiff, SpecDiff

logger = logging.getLogger("akashic.differ")

_DRIFT_ANALYSIS_PROMPT = """\
You are a product-alignment auditor. You've been given a set of fields where \
the intended spec and the implicit spec (what the product actually communicates) \
both have values but they differ. Your job is to assess each difference.

For each field, return a JSON object with:
- **key**: The field key exactly as provided (e.g. "product_identity.jtbd")
- **status**: One of:
  - "aligned" — same meaning, just different wording. The product communicates \
what was intended despite surface-level text differences.
  - "minor_drift" — small difference that may or may not matter. The core intent \
is preserved but there's a nuance gap.
  - "major_drift" — meaningful misalignment. The product communicates something \
substantively different from what was intended.
- **note**: 1-2 sentences explaining the difference. Be specific about what \
changed and why it matters (or doesn't). Reference actual content from both sides.

Return a JSON array of objects. Example:
```
[
  {{"key": "product_identity.jtbd", "status": "minor_drift", "note": "Intended focuses on 'minimizing time' while implicit emphasizes 'maximizing accuracy' — same domain but different optimization target."}},
  {{"key": "target_user.tech_level", "status": "aligned", "note": "Both describe a technical user; 'Technical' vs 'Expert developer' is a wording difference, not a real gap."}}
]
```

Rules:
- Be precise. "Minor drift" is not a hedge — it means the core is right but a detail diverges.
- "Major drift" means the product is communicating something the spec didn't intend, or failing \
to communicate something it did intend. This is the signal that matters.
- For list fields (anti_goals, feature_stack, etc.), assess whether the SETS meaningfully overlap \
or diverge, not whether the exact wording matches.
- Respond with ONLY the raw JSON array. No markdown, no commentary.\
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

    flags_diff = _diff_field(
        getattr(intended, "flags", []),
        getattr(implicit, "flags", []),
    )

    return SectionDiff(fields=fields, flags=flags_diff)


def diff_specs(intended: ImplicitSpec, implicit: ImplicitSpec) -> SpecDiff:
    """Produce a structured diff between intended and implicit specs.

    The output mirrors the ImplicitSpec shape: each section contains a
    FieldDiff for every leaf field, with a status indicating alignment.

    Statuses:
        aligned          — both present and equal (structural)
        drift            — both present but different (pre-LLM analysis)
        missing_intended — implicit has it, intended spec doesn't mention it
        missing_implicit — intended spec expects it, implicit doesn't show it
        both_empty       — neither spec addresses this field

    After LLM analysis, "drift" fields are refined to:
        aligned      — same meaning, different wording
        minor_drift  — small nuance gap, core intent preserved
        major_drift  — meaningful misalignment
    """
    return SpecDiff(
        product_identity=_diff_section(intended.product_identity, implicit.product_identity),
        target_user=_diff_section(intended.target_user, implicit.target_user),
        value_hierarchy=_diff_section(intended.value_hierarchy, implicit.value_hierarchy),
        workflows=_diff_section(intended.workflows, implicit.workflows),
        onboarding=_diff_section(intended.onboarding, implicit.onboarding),
        emotional_register=_diff_section(intended.emotional_register, implicit.emotional_register),
    )


def _collect_drift_fields(diff: SpecDiff) -> list[tuple[str, FieldDiff]]:
    """Collect all fields with status 'drift' as (dotted_key, field_diff) pairs."""
    drift_fields: list[tuple[str, FieldDiff]] = []
    for section_name in ("product_identity", "target_user", "value_hierarchy",
                         "workflows", "onboarding", "emotional_register"):
        section: SectionDiff = getattr(diff, section_name)
        for field_name, fd in section.fields.items():
            if fd.status == "drift":
                drift_fields.append((f"{section_name}.{field_name}", fd))
        if section.flags.status == "drift":
            drift_fields.append((f"{section_name}.flags", section.flags))
    return drift_fields


def _format_drift_value(value: str | int | list | dict | None) -> str:
    """Format a field value for the LLM prompt."""
    if isinstance(value, (list, dict)):
        return json.dumps(value, indent=2)
    return str(value) if value is not None else ""


async def analyze_drift(
    diff: SpecDiff,
    api_key: str,
    model: str,
    base_url: str | None = None,
) -> SpecDiff:
    """Use an LLM to semantically analyze all 'drift' fields in a SpecDiff.

    Refines each 'drift' status to 'aligned', 'minor_drift', or 'major_drift'
    and adds an explanatory note. Mutates the diff in place and returns it.
    """
    drift_fields = _collect_drift_fields(diff)
    if not drift_fields:
        return diff

    llm = create_llm_client(api_key=api_key, model=model, base_url=base_url)

    # Build one prompt with all drift fields
    lines = []
    for key, fd in drift_fields:
        lines.append(f"### {key}")
        lines.append(f"**Intended:** {_format_drift_value(fd.intended)}")
        lines.append(f"**Implicit:** {_format_drift_value(fd.implicit)}")
        lines.append("")

    user_text = f"""\
The following fields differ between the intended spec and the implicit spec \
(what the product actually communicates). Assess each one.

{chr(10).join(lines)}

Return a JSON array with one entry per field."""

    response = await llm.chat(
        model=model,
        max_tokens=4096,
        system=_DRIFT_ANALYSIS_PROMPT,
        messages=[{"role": "user", "content": user_text}],
    )

    raw_text = ""
    for block in response.content:
        if block.type == "text" and block.text:
            raw_text = block.text.strip()
            break

    logger.debug("Drift analysis raw response (%d chars):\n%s", len(raw_text), raw_text[:2000])

    # Parse the JSON array
    analyses = _extract_json_array(raw_text)
    if analyses is None:
        logger.warning("Could not parse drift analysis response, leaving statuses as 'drift'")
        return diff

    # Build a lookup from key → analysis
    analysis_map: dict[str, dict] = {}
    for entry in analyses:
        if isinstance(entry, dict) and "key" in entry:
            analysis_map[entry["key"]] = entry

    # Apply results back to the diff
    valid_statuses = {"aligned", "minor_drift", "major_drift"}
    for key, fd in drift_fields:
        if key in analysis_map:
            a = analysis_map[key]
            status = a.get("status", "drift")
            if status in valid_statuses:
                fd.status = status
            fd.note = a.get("note", "")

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
