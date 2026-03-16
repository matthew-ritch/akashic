"""Render a spec-diff report as a standalone HTML page."""

from __future__ import annotations

import re
from pathlib import Path

from akashic.models import FieldDiff, ImplicitSpec, ScanMeta, SectionDiff, SpecDiff


def _esc(text: str) -> str:
    return (text.replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


_CITE_RE = re.compile(r"\[(\d+)\]")


def _cite(text: str, sources: list, thumb_map: dict[int, str], prefix: str) -> str:
    """Convert [N] markers to superscript citation links with popover data.

    prefix distinguishes intended ('i') vs implicit ('m') source numbering
    so both can coexist on the same page without collision.
    """
    def _repl(m: re.Match) -> str:
        n = int(m.group(1))
        if sources and 1 <= n <= len(sources):
            src = sources[n - 1]
            detail = _esc(getattr(src, "detail", str(src))).replace("'", "&#39;")
            url = _esc(getattr(src, "url", "")) if getattr(src, "url", "") else ""
            href = url or f"#src-{prefix}{n}"
            target = ' target="_blank" rel="noopener"' if url else ""
            thumb = thumb_map.get(n, "")
            thumb_attr = f" data-thumb='{_esc(thumb)}'" if thumb else ""
            icon = "▣" if thumb else ""
            return (
                f'<sup class="cite">'
                f'<a href="{href}"{target} data-detail=\'{detail}\'{thumb_attr}>[{icon}{n}]</a>'
                f'</sup>'
            )
        return f"[{n}]"
    return _CITE_RE.sub(_repl, text)


def _build_thumb_map(sources: list, screenshot_paths: list[str]) -> dict[int, str]:
    result: dict[int, str] = {}
    used: set[int] = set()
    for i, src in enumerate(sources, 1):
        ss_num = getattr(src, "screenshot", None)
        if ss_num and 1 <= ss_num <= len(screenshot_paths) and ss_num not in used:
            used.add(ss_num)
            fname = Path(screenshot_paths[ss_num - 1]).name
            result[i] = f"screenshots/{fname}"
    return result


def _format_value(
    value: str | int | list | dict | None,
    sources: list,
    thumb_map: dict[int, str],
    prefix: str,
) -> str:
    """Render a field value as HTML with live citations."""
    if value is None:
        return '<span class="empty">&mdash;</span>'
    if isinstance(value, str):
        if not value.strip():
            return '<span class="empty">&mdash;</span>'
        return _cite(_esc(value), sources, thumb_map, prefix)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, list):
        if not value:
            return '<span class="empty">&mdash;</span>'
        # Detect specific structured shapes
        if isinstance(value[0], dict):
            if "will_try" in value[0]:
                return _render_cog_walkthrough(value)
            if "steps" in value[0] and "name" in value[0]:
                return _render_journeys(value, sources, thumb_map, prefix)
            if "prominence" in value[0] and "feature" in value[0]:
                return _render_feature_stack(value, sources, thumb_map, prefix)
            if "primary_element" in value[0] and "page" in value[0]:
                return _render_per_page(value, sources, thumb_map, prefix)
        items = []
        for item in value:
            if isinstance(item, dict):
                parts = []
                for k, v in item.items():
                    if v and str(v).strip():
                        rendered = _cite(_esc(str(v)), sources, thumb_map, prefix)
                        parts.append(f"<strong>{_esc(str(k))}</strong>: {rendered}")
                items.append("<br>".join(parts) if parts else _esc(str(item)))
            else:
                items.append(_cite(_esc(str(item)), sources, thumb_map, prefix))
        return "<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>"
    if isinstance(value, dict):
        if not value:
            return '<span class="empty">&mdash;</span>'
        # Detect color_semantics shape (keys are color names)
        if _looks_like_colors(value):
            return _render_color_semantics(value, sources, thumb_map, prefix)
        rows = "".join(
            f"<tr><td>{_esc(str(k))}</td><td>{_cite(_esc(str(v)), sources, thumb_map, prefix)}</td></tr>"
            for k, v in value.items()
        )
        return f'<table class="kv">{rows}</table>'
    return _esc(str(value))


def _render_cog_walkthrough(steps: list[dict]) -> str:
    """Render a cog walkthrough as a grid table."""
    cls_map = {"Pass": "cw-pass", "Friction": "cw-friction", "Fail": "cw-fail"}
    html = '<div class="cw">'
    html += '<div class="cw-h">Step</div><div class="cw-h">Try</div><div class="cw-h">See</div><div class="cw-h">Link</div><div class="cw-h">Progress</div>'
    for s in steps:
        step = _esc(str(s.get("step", "")))
        html += f'<div>{step}</div>'
        for col in ("will_try", "will_notice", "will_connect", "will_see_progress"):
            v = str(s.get(col, ""))
            c = cls_map.get(v, "")
            html += f'<div class="{c}">{_esc(v)}</div>'
        reason = str(s.get("reason", "")).strip()
        if reason:
            html += f'<div class="cw-reason">{_esc(reason)}</div>'
    html += '</div>'
    return html


def _render_journeys(
    journeys: list[dict],
    sources: list,
    thumb_map: dict[int, str],
    prefix: str,
) -> str:
    """Render journeys as a table with Name, Steps, Success State columns."""
    rows = '<tr><th>Journey</th><th>Steps</th><th>Success State</th></tr>'
    for j in journeys:
        name = _cite(_esc(str(j.get("name", ""))), sources, thumb_map, prefix)
        steps_list = j.get("steps", [])
        steps = " → ".join(_esc(str(s)) for s in steps_list) if steps_list else ""
        success = _cite(_esc(str(j.get("success_state", ""))), sources, thumb_map, prefix)
        rows += f'<tr><td>{name}</td><td>{steps}</td><td>{success}</td></tr>'
    return f'<table class="kv">{rows}</table>'


def _render_feature_stack(
    features: list[dict],
    sources: list,
    thumb_map: dict[int, str],
    prefix: str,
) -> str:
    """Render feature stack as a table with Feature, Prominence, Clicks, Kano columns."""
    rows = '<tr><th>Feature</th><th>Prominence</th><th>Clicks</th><th>Kano</th></tr>'
    for f in features:
        feat = _cite(_esc(str(f.get("feature", ""))), sources, thumb_map, prefix)
        prom = _esc(str(f.get("prominence", "")))
        clicks_val = f.get("clicks_from_home")
        clicks = str(clicks_val) if clicks_val is not None else "?"
        kano = _esc(str(f.get("kano", "")))
        rows += f'<tr><td>{feat}</td><td>{prom}</td><td>{clicks}</td><td>{kano}</td></tr>'
    return f'<table class="kv">{rows}</table>'


def _render_per_page(
    pages: list[dict],
    sources: list,
    thumb_map: dict[int, str],
    prefix: str,
) -> str:
    """Render per-page checks as a table with Page, Primary Element, User Action columns."""
    rows = '<tr><th>Page</th><th>Primary Element</th><th>User Action</th></tr>'
    for p in pages:
        page = _cite(_esc(str(p.get("page", ""))), sources, thumb_map, prefix)
        elem = _cite(_esc(str(p.get("primary_element", ""))), sources, thumb_map, prefix)
        action = _cite(_esc(str(p.get("user_action", ""))), sources, thumb_map, prefix)
        rows += f'<tr><td>{page}</td><td>{elem}</td><td>{action}</td></tr>'
    return f'<table class="kv">{rows}</table>'


_COLOR_WORDS = {
    "red", "green", "blue", "yellow", "orange", "purple", "pink", "black",
    "white", "gray", "grey", "brown", "cyan", "magenta", "teal", "navy",
    "indigo", "violet", "lime", "gold", "silver", "coral", "salmon",
}


def _looks_like_colors(d: dict) -> bool:
    """Heuristic: keys are color names."""
    return any(str(k).lower() in _COLOR_WORDS for k in d)


def _render_color_semantics(
    d: dict,
    sources: list,
    thumb_map: dict[int, str],
    prefix: str,
) -> str:
    """Render color semantics with swatches."""
    rows = '<tr><th>Color</th><th>Meaning</th></tr>'
    for color, meaning in d.items():
        swatch = f'<span class="swatch" style="background:{_esc(str(color))}"></span> '
        rows += f'<tr><td>{swatch}{_esc(str(color))}</td><td>{_cite(_esc(str(meaning)), sources, thumb_map, prefix)}</td></tr>'
    return f'<table class="kv">{rows}</table>'


_STATUS_WORD = {
    "aligned": "aligned",
    "minor_drift": "minor drift",
    "major_drift": "major drift",
    "missing_intended": "not in spec",
    "missing_implicit": "not in product",
    "both_empty": "empty",
    "skipped": "skipped",
}


def _field_label(name: str) -> str:
    return name.replace("_", " ").title()


def _score_descriptor(score: int | None) -> str:
    if score is None:
        return ""
    return {
        4: "Perfect alignment",
        3: "Aligned, minor gaps",
        2: "Moderate drift",
        1: "Significant drift",
        0: "Misaligned",
    }.get(score, "")


def _score_color_cls(score: int | None) -> str:
    """Return CSS class for score-based color tinting."""
    if score is None:
        return ""
    return f"clr-{max(0, min(4, score))}"


def _overall_color_cls(overall: float | None) -> str:
    if overall is None:
        return ""
    return _score_color_cls(round(overall))


_SECTION_NAMES = [
    ("product_identity", "Product Identity"),
    ("target_user", "Target User"),
    ("value_hierarchy", "Value Hierarchy"),
    ("workflows", "Workflows"),
    ("onboarding", "Onboarding"),
    ("emotional_register", "Emotional Register"),
]


def render_diff_report(
    diff: SpecDiff,
    meta: ScanMeta,
    intended_spec: ImplicitSpec | None = None,
    implicit_spec: ImplicitSpec | None = None,
    screenshot_paths: list[str] | None = None,
) -> str:
    """Render a standalone HTML diff report with citations."""
    from urllib.parse import urlparse
    host = urlparse(meta.target_url).hostname or meta.target_url

    # Build source/citation maps
    i_sources = (intended_spec.sources or []) if intended_spec else []
    m_sources = (implicit_spec.sources or []) if implicit_spec else []
    m_thumbs = _build_thumb_map(m_sources, screenshot_paths or []) if screenshot_paths else {}
    i_thumbs: dict[int, str] = {}  # intended spec rarely has screenshots

    # Overall score
    scores = []
    for key, _ in _SECTION_NAMES:
        scores.append(getattr(diff, key).score)
    valid_scores = [s for s in scores if s is not None]
    overall = round(sum(valid_scores) / len(valid_scores), 1) if valid_scores else None
    overall_display = f"{overall:.1f}" if overall is not None else "&mdash;"

    # Build section details
    sections_html = ""
    for key, label in _SECTION_NAMES:
        section = getattr(diff, key)
        s = section.score
        score_str = str(s) if s is not None else "&mdash;"

        fields_html = ""
        for fname, fd in section.fields.items():
            if fd.status in ("skipped", "both_empty") or fname == "flags":
                continue
            fields_html += _render_field(fname, fd, i_sources, m_sources, i_thumbs, m_thumbs)

        scls = _score_color_cls(s)
        sections_html += f'''<section class="sec" id="{key}">
  <div class="sec-head" data-section="{key}">
    <span class="sec-score {scls}">{score_str}<span class="sec-score-denom">/4</span></span>
    <span class="sec-title">{_esc(label)}</span>
    <span class="toggle-icon">+</span>
  </div>
  <div class="sec-body">{fields_html}</div>
</section>
'''

    # Sources footnotes — number is hoverable if there's an image or link
    sources_html = ""
    if i_sources:
        items = ""
        for i, src in enumerate(i_sources, 1):
            detail = _esc(src.detail)
            url = _esc(src.url) if src.url else ""
            thumb = i_thumbs.get(i, "")
            has_popup = bool(thumb or url)
            if has_popup:
                href = url or f"#src-i{i}"
                target = ' target="_blank" rel="noopener"' if url else ""
                thumb_attr = f" data-thumb='{_esc(thumb)}'" if thumb else ""
                # Only show URL in popup if no image
                popup_text = _esc(url).replace("'", "&#39;") if url and not thumb else ""
                detail_attr = f" data-detail='{popup_text}'" if popup_text else ""
                icon = "▣ " if thumb else ""
                num_link = f'<span class="cite src-cite"><a href="{href}"{target}{detail_attr}{thumb_attr}>{icon}{i}</a></span>'
            else:
                num_link = f'<span class="src-num">{i}</span>'
            items += f'<li id="src-i{i}">{num_link} {detail}</li>'
        sources_html += f'<div class="src-block"><p class="src-heading">Specification sources</p><ul class="src-list">{items}</ul></div>'
    if m_sources:
        items = ""
        for i, src in enumerate(m_sources, 1):
            detail = _esc(src.detail)
            url = _esc(src.url) if src.url else ""
            thumb = m_thumbs.get(i, "")
            has_popup = bool(thumb or url)
            if has_popup:
                href = url or f"#src-m{i}"
                target = ' target="_blank" rel="noopener"' if url else ""
                thumb_attr = f" data-thumb='{_esc(thumb)}'" if thumb else ""
                popup_text = _esc(url).replace("'", "&#39;") if url and not thumb else ""
                detail_attr = f" data-detail='{popup_text}'" if popup_text else ""
                icon = "▣ " if thumb else ""
                num_link = f'<span class="cite src-cite"><a href="{href}"{target}{detail_attr}{thumb_attr}>{icon}{i}</a></span>'
            else:
                num_link = f'<span class="src-num">{i}</span>'
            items += f'<li id="src-m{i}">{num_link} {detail}</li>'
        sources_html += f'<div class="src-block"><p class="src-heading">Reality sources</p><ul class="src-list">{items}</ul></div>'

    # Headline insight
    headline_html = ""
    if diff.headline:
        headline_html = f'<p class="headline">{_esc(diff.headline)}</p>'

    # TL;DR findings
    tldr_html = ""
    if diff.tldr:
        items = "".join(f"<li>{_esc(item)}</li>" for item in diff.tldr)
        tldr_html = f'<div class="tldr"><p class="tldr-heading">Key findings</p><ul>{items}</ul></div>'

    return _TEMPLATE.format(
        target_host=_esc(host),
        target_url=_esc(meta.target_url),
        timestamp=_esc(meta.timestamp),
        overall_score=overall_display,
        overall_cls=_overall_color_cls(overall),
        headline=headline_html,
        tldr=tldr_html,
        sections=sections_html,
        sources=sources_html,
    )


def _render_field(
    name: str,
    fd: FieldDiff,
    i_sources: list,
    m_sources: list,
    i_thumbs: dict[int, str],
    m_thumbs: dict[int, str],
) -> str:
    status = _STATUS_WORD.get(fd.status, fd.status)
    status_cls = fd.status.replace("_", "-") if fd.status else "empty"

    html = f'<div class="fd" data-status="{_esc(fd.status)}">'
    html += f'<div class="fd-head">'
    html += f'<span class="toggle-icon">+</span>'
    html += f'<span class="fd-label">{_esc(_field_label(name))}</span>'
    html += f'<span class="fd-st fd-st-{status_cls}">{_esc(status)}</span>'
    html += '</div>'

    if fd.status in ("both_empty", "skipped"):
        if fd.note:
            html += f'<div class="fd-body"><p class="fd-note">{_esc(fd.note)}</p></div>'
        html += '</div>'
        return html

    # Comparison (hidden until clicked)
    intended_html = _format_value(fd.intended, i_sources, i_thumbs, "i")
    implicit_html = _format_value(fd.implicit, m_sources, m_thumbs, "m")

    html += '<div class="fd-body">'
    html += '<div class="fd-pair">'
    html += f'<div class="fd-col fd-int"><p class="fd-col-label">Specification</p><div class="fd-val">{intended_html}</div></div>'
    html += f'<div class="fd-col fd-imp"><p class="fd-col-label">Reality</p><div class="fd-val">{implicit_html}</div></div>'
    html += '</div>'

    if fd.note:
        html += f'<p class="fd-note">{_esc(fd.note)}</p>'

    html += '</div></div>'
    return html


_TEMPLATE = """\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Akashic &mdash; {target_host}</title>
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}

  body {{
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto,
      Helvetica, Arial, sans-serif;
    -webkit-font-smoothing: antialiased;
    text-rendering: optimizeLegibility;
    font-size: 16px;
    font-weight: 400;
    line-height: 1.6;
    color: #111;
    background: #fff;
    padding: 3rem 2rem 6rem;
    max-width: 960px;
    margin: 0 auto;
  }}
  a {{ color: inherit; }}
  a:hover {{ color: #000; }}
  ::selection {{ background: rgba(0,0,0,0.08); }}

  /* ── header ── */
  .hdr {{ margin-bottom: 3rem; }}
  .hdr-brand {{
    font-size: 14px;
    opacity: 0.35;
    margin-bottom: 0.75rem;
  }}
  .hdr h1 {{
    font-size: 22px;
    font-weight: 500;
    line-height: 1.35;
    margin-bottom: 0.25rem;
  }}
  .hdr p {{
    font-size: 14px;
    opacity: 0.4;
  }}

  /* ── score colors (dark-tinted, close to black) ── */
  .clr-4 {{ color: #2a7a42; }}
  .clr-3 {{ color: #2a7a42; }}
  .clr-2 {{ color: #8a6d2a; }}
  .clr-1 {{ color: #a33; }}
  .clr-0 {{ color: #a33; }}

  /* ── score row (premise + score) ── */
  .score-row {{
    display: flex;
    align-items: center;
    gap: 0;
    margin-bottom: 0.25rem;
  }}
  .score-block {{
    display: flex;
    flex-direction: column;
  }}

  /* ── premise ── */
  .premise {{
    display: flex;
    align-items: center;
    gap: 0;
    font-size: 14px;
    margin-bottom: 2rem;
  }}
  .premise-inputs {{
    position: relative;
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    gap: 1.2rem;
    padding-right: 14px;
  }}
  .premise-inputs::after {{
    content: '';
    position: absolute;
    right: 0;
    top: 0.5em;
    bottom: 0.5em;
    width: 10px;
    border: 1px solid rgba(0,0,0,0.25);
    border-left: none;
    border-radius: 0 4px 4px 0;
  }}
  .premise-label {{
    color: rgba(0,0,0,0.55);
    font-weight: 500;
    line-height: 1;
  }}
  .premise-bracket {{ display: none; }}
  .premise-arrow {{
    width: 24px;
    height: 1px;
    background: rgba(0,0,0,0.25);
    flex-shrink: 0;
  }}

  /* ── headline ── */
  .headline {{
    font-size: 16px;
    line-height: 1.55;
    max-width: 600px;
    margin-bottom: 0.5rem;
    font-weight: 400;
  }}

  /* ── tldr ── */
  .tldr {{
    margin-bottom: 3rem;
  }}
  .tldr-heading {{
    font-size: 13px;
    font-weight: 500;
    opacity: 0.3;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    margin-bottom: 0.5rem;
  }}
  .tldr ul {{
    margin: 0;
    padding-left: 1.2em;
    font-size: 15px;
    line-height: 1.65;
    opacity: 0.55;
    max-width: 600px;
  }}
  .tldr ul li {{
    margin-bottom: 0.35rem;
    list-style: disc;
  }}

  /* ── overall ── */
  .overall {{
    font-size: 64px;
    font-weight: 500;
    letter-spacing: -0.03em;
    line-height: 1;
    margin-bottom: 0.25rem;
  }}
  .overall-sub {{
    font-size: 14px;
    opacity: 0.35;
    margin-bottom: 0;
  }}

  /* ── sections ── */
  .sec {{
    margin-bottom: 0;
    border-top: 1px solid rgba(0,0,0,0.08);
  }}
  .sec-head {{
    display: flex;
    align-items: baseline;
    gap: 0.75rem;
    padding: 1.25rem 0 1rem;
    cursor: pointer;
    user-select: none;
  }}
  .sec-score {{
    font-size: 20px;
    font-weight: 500;
    min-width: 1.5rem;
    text-align: right;
  }}
  .sec-score-denom {{
    font-size: 13px;
    font-weight: 400;
    opacity: 0.3;
  }}
  .sec-title {{
    font-size: 16px;
    font-weight: 500;
  }}
  .toggle-icon {{
    font-size: 14px;
    font-weight: 400;
    color: rgba(0,0,0,0.3);
    line-height: 1;
    width: 1em;
    text-align: center;
    flex-shrink: 0;
    transition: color 0.1s;
  }}
  .sec-head .toggle-icon {{
    font-size: 16px;
    margin-left: 0.25rem;
  }}
  .sec-body {{
    display: none;
    padding: 0 0 2rem 2.75rem;
  }}
  .sec.open .sec-body {{
    display: block;
  }}

  /* ── field diff ── */
  .fd {{
    border-top: 1px solid rgba(0,0,0,0.06);
  }}
  .fd:first-child {{
    border-top: none;
  }}
  .fd-head {{
    display: flex;
    align-items: baseline;
    gap: 0.5rem;
    padding: 0.5rem 0;
    cursor: pointer;
    user-select: none;
  }}
  .fd-head:hover {{
    opacity: 0.7;
  }}
  .fd-body {{
    display: none;
    padding: 0 0 1rem 0;
  }}
  .fd.open .fd-body {{
    display: block;
  }}
  .fd-label {{
    font-size: 14px;
    font-weight: 400;
    opacity: 0.45;
    line-height: 1.4;
  }}
  .fd-st {{
    font-size: 12px;
    font-weight: 500;
  }}
  .fd-st-aligned {{ color: #2a7a42; }}
  .fd-st-minor-drift {{ color: #8a6d2a; }}
  .fd-st-major-drift {{ color: #a33; font-weight: 600; }}
  .fd-st-missing-intended {{ color: #6a4a9a; }}
  .fd-st-missing-implicit {{ color: #a33; font-weight: 600; }}
  .fd-st-skipped {{ color: #888; }}
  .fd-st-empty {{ color: #888; }}

  /* ── comparison columns ── */
  .fd-pair {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 1.5rem;
    margin-bottom: 0.5rem;
  }}
  .fd-col-label {{
    font-size: 11px;
    font-weight: 500;
    opacity: 0.3;
    margin-bottom: 0.25rem;
    text-transform: uppercase;
    letter-spacing: 0.04em;
  }}
  .fd-val {{
    font-size: 15px;
    line-height: 1.55;
  }}
  .fd-val ul {{ margin: 0; padding-left: 1.2em; }}
  .fd-val ul li {{ margin-bottom: 4px; list-style: disc; font-size: 14px; }}
  .fd-val .kv {{ width: 100%; font-size: 14px; border-collapse: collapse; }}
  .fd-val .kv th {{ font-weight: 500; font-size: 11px; opacity: 0.4; text-transform: uppercase; letter-spacing: 0.03em; text-align: left; padding: 4px 12px 4px 0; border-bottom: 1px solid rgba(0,0,0,0.08); white-space: nowrap; }}
  .fd-val .kv td {{ padding: 4px 12px 4px 0; border-bottom: 1px solid rgba(0,0,0,0.04); vertical-align: top; }}
  .fd-val .kv td:first-child {{ white-space: nowrap; }}
  .fd-val .empty {{ opacity: 0.25; font-style: italic; }}

  /* ── cog walkthrough grid ── */
  .cw {{
    display: grid;
    grid-template-columns: 1.5fr repeat(4, auto);
    gap: 0;
    font-size: 13px;
  }}
  .cw > div {{
    padding: 5px 10px 5px 0;
    border-bottom: 1px solid rgba(0,0,0,0.04);
  }}
  .cw-h {{
    font-weight: 500;
    font-size: 11px;
    opacity: 0.4;
    text-transform: uppercase;
    letter-spacing: 0.03em;
    border-bottom: 1px solid rgba(0,0,0,0.08);
  }}
  .cw-pass {{ color: #16a34a; }}
  .cw-friction {{ color: #b45309; }}
  .cw-fail {{ color: #dc2626; }}
  .cw-reason {{
    grid-column: 1 / -1;
    font-size: 12px;
    opacity: 0.5;
    padding: 0 0 6px 12px;
  }}

  /* ── color swatch ── */
  .swatch {{
    display: inline-block;
    width: 12px; height: 12px;
    border-radius: 3px;
    vertical-align: middle;
    border: 1px solid rgba(0,0,0,0.15);
    margin-right: 2px;
  }}

  /* ── note ── */
  .fd-note {{
    font-size: 14px;
    opacity: 0.4;
    line-height: 1.55;
    max-width: 600px;
  }}

  /* ── citations ── */
  .cite {{
    font-size: 11px;
    line-height: 1;
    vertical-align: super;
    position: relative;
  }}
  .cite a {{
    color: #4361ee;
    text-decoration: underline;
    text-decoration-color: rgba(67,97,238,0.35);
    text-underline-offset: 1px;
    cursor: pointer;
  }}
  .cite a:hover {{
    color: #3a0ca3;
    text-decoration-color: #3a0ca3;
  }}
  .cite-popup {{
    position: absolute;
    bottom: calc(100% + 6px);
    left: 50%;
    transform: translateX(-50%);
    background: #1a1a1a;
    color: #e8e8e8;
    font-size: 13px;
    line-height: 1.45;
    padding: 8px 12px;
    border-radius: 4px;
    max-width: 360px;
    min-width: 160px;
    width: max-content;
    box-shadow: 0 4px 16px rgba(0,0,0,0.25);
    z-index: 1000;
    pointer-events: none;
    white-space: normal;
    transition: opacity 0.08s ease;
  }}
  .cite-popup img {{
    display: block;
    max-width: 320px;
    border-radius: 3px;
    margin-top: 6px;
  }}
  .cite-popup::after {{
    content: '';
    position: absolute;
    top: 100%;
    left: var(--arrow-left, 50%);
    transform: translateX(-50%);
    border: 5px solid transparent;
    border-top-color: #1a1a1a;
  }}
  .cite-popup.below {{
    bottom: auto;
    top: calc(100% + 6px);
  }}
  .cite-popup.below::after {{
    top: auto;
    bottom: 100%;
    border-top-color: transparent;
    border-bottom-color: #1a1a1a;
  }}
  .cite-overlay {{
    position: fixed;
    inset: 0;
    background: rgba(0,0,0,0.15);
    z-index: 999;
  }}

  /* ── sources footnotes ── */
  .sources {{
    margin-top: 4rem;
    padding-top: 2rem;
    border-top: 1px solid rgba(0,0,0,0.08);
  }}
  .src-block {{ margin-bottom: 1.5rem; }}
  .src-heading {{
    font-size: 13px;
    font-weight: 500;
    opacity: 0.35;
    margin-bottom: 0.25rem;
  }}
  .src-list {{
    margin: 0;
    padding: 0;
    font-size: 13px;
    line-height: 1.6;
    list-style: none;
  }}
  .src-list li {{
    margin-bottom: 4px;
    color: rgba(0,0,0,0.5);
  }}
  .src-cite {{
    font-size: 13px;
    vertical-align: baseline;
    line-height: 1;
  }}
  .src-num {{
    display: inline-block;
    min-width: 1.5em;
    text-align: right;
    margin-right: 0.5em;
    font-size: 13px;
  }}
  .src-cite a {{
    display: inline-block;
    min-width: 1.5em;
    text-align: right;
    margin-right: 0.5em;
    color: #4361ee;
    text-decoration: underline;
    text-decoration-color: rgba(67,97,238,0.35);
    cursor: pointer;
  }}
  .src-cite a:hover {{
    color: #3a0ca3;
    text-decoration-color: #3a0ca3;
  }}
  .src-url {{
    font-size: 12px;
    opacity: 0.6;
    text-decoration: underline;
    text-decoration-color: rgba(0,0,0,0.15);
  }}
  .sources a {{ text-decoration: underline; text-decoration-color: rgba(0,0,0,0.15); }}

  /* ── footer ── */
  .ftr {{
    margin-top: 4rem;
    font-size: 13px;
    opacity: 0.2;
  }}

  /* ── responsive ── */
  @media (max-width: 600px) {{
    body {{ padding: 1.5rem 1rem 4rem; }}
    .fd-pair {{ grid-template-columns: 1fr; gap: 1rem; }}
    .cite-popup {{
      position: fixed;
      bottom: 0; left: 0; right: 0;
      top: auto;
      transform: none;
      max-width: 100%; width: 100%;
      border-radius: 8px 8px 0 0;
      max-height: 70vh;
      overflow-y: auto;
      pointer-events: auto;
      padding: 16px;
    }}
    .cite-popup::after {{ display: none; }}
    .cite-popup img {{ max-width: 100%; }}
  }}
</style>
</head>
<body>

<div class="hdr">
  <p class="hdr-brand">◈ Akashic</p>
  <h1>{target_host}</h1>
  <p>{timestamp}</p>
</div>

<div class="score-row">
  <div class="premise">
    <div class="premise-inputs">
      <span class="premise-label">Specification</span>
      <span class="premise-label">Reality</span>
    </div>
    <div class="premise-bracket"></div>
    <div class="premise-arrow"></div>
  </div>
  <div class="score-block">
    <div class="overall {overall_cls}">{overall_score}<span style="font-size:24px;opacity:0.25"> / 4</span></div>
    <p class="overall-sub">overall alignment</p>
  </div>
</div>
{headline}

{tldr}
{sections}

<div class="sources">
  {sources}
</div>

<p class="ftr">Akashic v0 &mdash; spec alignment from blind navigation</p>

<script>
(function() {{
  // Section toggle
  document.querySelectorAll('.sec-head').forEach(function(h) {{
    h.addEventListener('click', function() {{
      var sec = h.closest('.sec');
      sec.classList.toggle('open');
      var icon = h.querySelector('.toggle-icon');
      if (icon) icon.textContent = sec.classList.contains('open') ? '\u2212' : '+';
    }});
  }});
  // Field toggle
  document.querySelectorAll('.fd-head').forEach(function(h) {{
    h.addEventListener('click', function() {{
      var fd = h.closest('.fd');
      fd.classList.toggle('open');
      var icon = h.querySelector('.toggle-icon');
      if (icon) icon.textContent = fd.classList.contains('open') ? '\u2212' : '+';
    }});
  }});
  // Citation popovers
  var popup = null, overlay = null;
  var isTouch = 'ontouchstart' in window || navigator.maxTouchPoints > 0;
  function clamp(a) {{
    if (!popup) return;
    popup.classList.remove('below');
    popup.style.left = '';
    popup.style.transform = '';
    var r = popup.getBoundingClientRect();
    if (r.top < 0) popup.classList.add('below');
    var r2 = popup.getBoundingClientRect();
    if (r2.left < 8) {{
      popup.style.left = '0';
      popup.style.transform = 'translateX(' + (8 - r2.left) + 'px)';
      popup.style.setProperty('--arrow-left', (a.getBoundingClientRect().left - popup.getBoundingClientRect().left + a.offsetWidth/2) + 'px');
    }} else if (r2.right > window.innerWidth - 8) {{
      var sh = r2.right - window.innerWidth + 8;
      popup.style.left = '0';
      popup.style.transform = 'translateX(-' + (r2.width/2 + sh) + 'px)';
      popup.style.setProperty('--arrow-left', (a.getBoundingClientRect().left - popup.getBoundingClientRect().left + a.offsetWidth/2) + 'px');
    }}
    popup.style.opacity = '1';
  }}
  function show(a) {{
    hide();
    var detail = a.getAttribute('data-detail');
    var thumb = a.getAttribute('data-thumb');
    if (!detail && !thumb) return;
    popup = document.createElement('span');
    popup.className = 'cite-popup';
    popup.style.opacity = '0';
    if (detail) popup.textContent = detail;
    if (thumb) {{
      var img = document.createElement('img');
      img.src = thumb;
      img.alt = 'Screenshot';
      if (!isTouch) img.onload = function() {{ clamp(a); }};
      popup.appendChild(img);
    }}
    a.closest('.cite').appendChild(popup);
    if (isTouch) {{
      overlay = document.createElement('div');
      overlay.className = 'cite-overlay';
      overlay.addEventListener('click', hide);
      document.body.appendChild(overlay);
      popup.style.opacity = '1';
    }} else {{ clamp(a); }}
  }}
  function hide() {{
    if (overlay) {{ overlay.remove(); overlay = null; }}
    if (popup) {{ popup.remove(); popup = null; }}
  }}
  document.addEventListener('pointerenter', function(e) {{
    if (isTouch) return;
    var a = e.target.closest('.cite a');
    if (a) show(a);
  }}, true);
  document.addEventListener('pointerleave', function(e) {{
    if (isTouch) return;
    if (e.target.closest('.cite a')) hide();
  }}, true);
  document.addEventListener('click', function(e) {{
    if (!isTouch) return;
    var a = e.target.closest('.cite a');
    if (a) {{
      e.preventDefault();
      var c = a.closest('.cite');
      if (popup && popup.parentElement === c) {{ hide(); }} else {{ show(a); }}
    }}
  }}, true);
}})();
</script>
</body>
</html>"""
