"""Render scan results as Rich CLI output and standalone HTML report."""

from __future__ import annotations

import re
from pathlib import Path

from rich.console import Console
from rich.text import Text

from akashic.models import ImplicitSpec, ScanMeta


# ── CLI output ──────────────────────────────────────────────────────────


def render_cli_output(result: dict, console: Console) -> None:
    """Print the implicit spec to the terminal using Rich, matching v0 mockup."""
    spec: ImplicitSpec = result["spec"]
    meta: ScanMeta = result["meta"]

    console.print()
    console.print(f"  Generating implicit spec as \"{meta.persona}\" ...")
    console.print()
    console.rule(style="dim")
    console.print()

    # §1 Product Identity
    _section_header(console, "§1 PRODUCT IDENTITY")
    _field(console, "JTBD", spec.product_identity.jtbd)
    _field(console, "Description", spec.product_identity.description)
    if spec.product_identity.anti_goals:
        _field(console, "Anti-goals", " · ".join(spec.product_identity.anti_goals))
    _flags(console, spec.product_identity.flags)
    console.print()

    # §2 Target User
    _section_header(console, "§2 TARGET USER")
    _field(console, "Persona", spec.target_user.role)
    if spec.target_user.work_context:
        _field(console, "Context", spec.target_user.work_context)
    _field(console, "Tech level", spec.target_user.tech_level)
    if spec.target_user.terms_present:
        recognized = ", ".join(spec.target_user.terms_recognized[:5])
        present = ", ".join(spec.target_user.terms_present[:5])
        if recognized:
            _field(console, "Terminology", f"{recognized} ✓")
        if present:
            _field(console, "", f"{present} present")
    _flags(console, spec.target_user.flags)
    console.print()

    # §3 Value Hierarchy
    _section_header(console, "§3 VALUE HIERARCHY")
    _field(console, "Value prop", spec.value_hierarchy.value_prop)
    if spec.value_hierarchy.feature_stack:
        console.print("  [dim]Priority[/dim]")
        for f in spec.value_hierarchy.feature_stack[:6]:
            clicks = f"{f.clicks_from_home} click{'s' if f.clicks_from_home != 1 else ''}" if f.clicks_from_home is not None else "?"
            console.print(f"                    {f.feature:<22s} {f.prominence:<8s} {clicks}")
    if spec.value_hierarchy.color_semantics:
        parts = [f"{color} = {meaning}" for color, meaning in spec.value_hierarchy.color_semantics.items()]
        _field(console, "Colors", " · ".join(parts))
    _flags(console, spec.value_hierarchy.flags)
    console.print()

    # §4 Workflows
    _section_header(console, "§4 WORKFLOWS")
    for i, journey in enumerate(spec.workflows.journeys[:3], 1):
        steps = " → ".join(journey.steps) if journey.steps else ""
        console.print(f"  [dim]Journey {i}[/dim]     {journey.name}")
        if steps:
            console.print(f"                    {steps}")
    if spec.workflows.friction_map:
        console.print("  [dim]Friction[/dim]")
        for step, level in spec.workflows.friction_map.items():
            console.print(f"                    {step}: {level}")
    _flags(console, spec.workflows.flags)
    console.print()

    # §5 Onboarding
    _section_header(console, "§5 ONBOARDING")
    _field(console, "First minute", spec.onboarding.first_minute)
    ttv = spec.onboarding.time_to_value
    if spec.onboarding.time_to_value_clicks is not None:
        ttv += f", {spec.onboarding.time_to_value_clicks} clicks"
    _field(console, "Time-to-value", ttv)
    if spec.onboarding.assessment:
        _field(console, "Tour", spec.onboarding.assessment)
    _flags(console, spec.onboarding.flags)
    console.print()

    # §6 Emotional Register
    _section_header(console, "§6 EMOTIONAL REGISTER")
    _field(console, "Emotion", spec.emotional_register.primary_emotion)
    if spec.emotional_register.feels_like:
        _field(console, "", f'"{spec.emotional_register.feels_like}"')
    _flags(console, spec.emotional_register.flags)
    console.print()

    console.rule(style="dim")


def _section_header(console: Console, title: str) -> None:
    console.print(f"  [bold]{title}[/bold]")
    console.print()


def _field(console: Console, label: str, value: str) -> None:
    if label:
        console.print(f"  [dim]{label:<16s}[/dim] {value}")
    else:
        console.print(f"                    {value}")


def _flags(console: Console, flags: list[str]) -> None:
    for flag in flags:
        text = flag.lstrip("⚠ ").strip()
        console.print(f"                    [yellow]⚠ {text}[/yellow]")


# ── HTML report ─────────────────────────────────────────────────────────

_HTML_TEMPLATE = """\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Akashic — {target_host}</title>
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica,
      Arial, sans-serif, 'Apple Color Emoji', 'Segoe UI Emoji', 'Segoe UI Symbol';
    -webkit-font-smoothing: antialiased;
    text-rendering: optimizeLegibility;
    font-size: 16px;
    font-weight: 400;
    line-height: 1.5;
    padding: 2rem;
    color: #091930;
    overflow-x: hidden;
  }}
  a {{ color: rgba(0, 0, 255, 1); text-decoration: none; }}
  a:hover {{ text-decoration: underline; }}
  p {{ max-width: 550px; margin-top: 0; }}
  ul {{ margin: 0; padding: 0; }}
  ul li {{ list-style: none; margin-bottom: 6px; }}

  /* 12-column grid sections — label left, content right */
  .section {{
    width: 100%;
    padding-bottom: 2.5rem;
    display: grid;
    grid-template-columns: repeat(12, 1fr);
    grid-gap: 2rem;
  }}
  .sec-label {{
    grid-column: 1 / 3;
    position: sticky;
    top: 0;
    align-self: start;
    padding-top: 2px;
  }}
  .sec-label .title {{
    font-weight: 500;
    font-size: 14px;
    opacity: 0.5;
    text-transform: uppercase;
    letter-spacing: 0.04em;
  }}
  .sec-content {{
    grid-column: 3 / 9;
  }}

  /* Fields within a section */
  .field {{
    margin-bottom: 1.25rem;
  }}
  .field-label {{
    font-size: 12px;
    font-weight: 500;
    opacity: 0.4;
    text-transform: uppercase;
    letter-spacing: 0.03em;
    margin-bottom: 2px;
  }}
  .field-value {{
    font-size: 16px;
    max-width: 550px;
  }}
  .field-note {{
    font-size: 13px;
    opacity: 0.5;
    margin-top: 2px;
  }}

  /* Flags */
  .flag {{
    font-size: 14px;
    color: #b45309;
    margin-top: 4px;
    max-width: 550px;
  }}
  .flags {{
    margin-top: 0.75rem;
    padding-top: 0.75rem;
    border-top: 1px solid rgba(0,0,0,0.06);
  }}

  /* Citations */
  .cite {{
    font-size: 11px;
    line-height: 1;
    vertical-align: super;
    position: relative;
  }}
  .cite a {{
    color: #4361ee;
    text-decoration: underline;
    text-decoration-color: rgba(67, 97, 238, 0.35);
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
    font-size: 12.5px;
    line-height: 1.45;
    padding: 8px 12px;
    border-radius: 6px;
    max-width: 380px;
    min-width: 180px;
    width: max-content;
    box-shadow: 0 4px 16px rgba(0,0,0,0.22);
    z-index: 1000;
    pointer-events: none;
    white-space: normal;
    transition: opacity 0.08s ease;
  }}
  .cite-popup img {{
    display: block;
    max-width: 340px;
    border-radius: 4px;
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
  .sources {{
    font-size: 13px;
    opacity: 0.6;
    max-width: 550px;
  }}
  .sources ol {{
    margin: 0;
    padding-left: 1.5em;
  }}
  .sources li {{
    margin-bottom: 4px;
    list-style: decimal;
  }}
  .sources .src-url {{
    opacity: 0.6;
    font-size: 12px;
  }}

  /* Lists */
  .items li {{
    font-size: 15px;
    margin-bottom: 4px;
  }}

  /* Tables */
  .stack {{
    width: 100%;
    max-width: 550px;
    font-size: 14px;
    border-collapse: collapse;
  }}
  .stack th {{
    font-weight: 500;
    font-size: 11px;
    opacity: 0.4;
    text-transform: uppercase;
    letter-spacing: 0.03em;
    text-align: left;
    padding: 4px 12px 4px 0;
    border-bottom: 1px solid rgba(0,0,0,0.08);
  }}
  .stack td {{
    padding: 5px 12px 5px 0;
    border-bottom: 1px solid rgba(0,0,0,0.04);
  }}
  .stack tr:last-child td {{ border-bottom: none; }}
  .swatch {{
    display: inline-block;
    width: 12px; height: 12px;
    border-radius: 3px;
    vertical-align: middle;
    border: 1px solid rgba(0,0,0,0.15);
  }}

  /* Cog walkthrough grid */
  .cw {{
    display: grid;
    grid-template-columns: 1.5fr repeat(4, auto);
    gap: 0;
    font-size: 13px;
    max-width: 550px;
  }}
  .cw > div {{
    padding: 5px 10px 5px 0;
    border-bottom: 1px solid rgba(0,0,0,0.04);
  }}
  .cw .wh {{
    font-weight: 500;
    font-size: 11px;
    opacity: 0.4;
    text-transform: uppercase;
    letter-spacing: 0.03em;
    border-bottom: 1px solid rgba(0,0,0,0.08);
  }}
  .pass {{ color: #16a34a; }}
  .friction {{ color: #b45309; }}
  .fail {{ color: #dc2626; }}

  /* Journey steps */
  .journey {{
    margin-bottom: 1rem;
  }}
  .journey-name {{
    font-weight: 500;
  }}
  .journey-steps {{
    font-size: 14px;
    opacity: 0.6;
    margin-top: 2px;
  }}
  .journey-success {{
    font-size: 13px;
    opacity: 0.4;
    margin-top: 2px;
  }}

  /* Header */
  .header {{
    padding-bottom: 2rem;
    margin-bottom: 1rem;
    display: grid;
    grid-template-columns: repeat(12, 1fr);
    grid-gap: 2rem;
  }}
  .header-title {{
    grid-column: 1 / 3;
  }}
  .header-title .brand {{
    font-weight: 500;
    font-size: 16px;
  }}
  .header-desc {{
    grid-column: 3 / 9;
  }}
  .header-desc .headline {{
    font-size: 20px;
    font-weight: 500;
    margin-bottom: 6px;
    max-width: 550px;
  }}
  .header-desc .sub {{
    font-size: 14px;
    opacity: 0.5;
  }}
  .header-meta {{
    grid-column: 10 / -1;
    text-align: right;
    font-size: 12px;
    opacity: 0.4;
  }}

  /* Divider */
  .divider {{
    border: none;
    border-top: 1px solid rgba(0,0,0,0.08);
    margin-bottom: 2rem;
  }}

  /* Footer */
  .footer {{
    padding-top: 2rem;
    margin-top: 1rem;
    border-top: 1px solid rgba(0,0,0,0.08);
    font-size: 13px;
    opacity: 0.4;
    display: grid;
    grid-template-columns: repeat(12, 1fr);
    grid-gap: 2rem;
  }}
  .footer-left {{ grid-column: 1 / 3; }}
  .footer-right {{ grid-column: 3 / 9; }}

  /* Responsive */
  @media only screen and (max-width: 768px) {{
    .sec-label {{ grid-column: 1 / -1; position: static; }}
    .sec-content {{ grid-column: 1 / -1; }}
    .header-title {{ grid-column: 1 / -1; }}
    .header-desc {{ grid-column: 1 / -1; }}
    .header-meta {{ grid-column: 1 / -1; text-align: left; }}
    .footer-left {{ grid-column: 1 / -1; }}
    .footer-right {{ grid-column: 1 / -1; }}
    .section {{ grid-gap: 0; }}
    .cite-popup {{
      position: fixed;
      bottom: 0;
      left: 0;
      right: 0;
      top: auto;
      transform: none;
      max-width: 100%;
      width: 100%;
      border-radius: 12px 12px 0 0;
      max-height: 70vh;
      overflow-y: auto;
      pointer-events: auto;
      padding: 16px;
      font-size: 14px;
    }}
    .cite-popup::after {{ display: none; }}
    .cite-popup.below {{ top: auto; bottom: 0; }}
    .cite-popup img {{ max-width: 100%; }}
  }}
  .cite-overlay {{
    position: fixed;
    inset: 0;
    background: rgba(0,0,0,0.3);
    z-index: 999;
  }}
</style>
</head>
<body>

  <div class="header">
    <div class="header-title">
      <p class="brand">◈ Akashic</p>
    </div>
    <div class="header-desc">
      <p class="headline">What {target_host} communicates to a first-time {persona}</p>
      <p class="sub">{total_steps} actions · {screenshots_taken} screenshots · {timestamp}</p>
    </div>
    <div class="header-meta">
      {target_url}
    </div>
  </div>

  <hr class="divider">

  <section class="section">
    <div class="sec-label"><p class="title">Product Identity</p></div>
    <div class="sec-content">{sec1_fields}</div>
  </section>

  <section class="section">
    <div class="sec-label"><p class="title">Target User</p></div>
    <div class="sec-content">{sec2_fields}</div>
  </section>

  <section class="section">
    <div class="sec-label"><p class="title">Value Hierarchy</p></div>
    <div class="sec-content">{sec3_fields}</div>
  </section>

  <section class="section">
    <div class="sec-label"><p class="title">Workflows</p></div>
    <div class="sec-content">{sec4_fields}</div>
  </section>

  <section class="section">
    <div class="sec-label"><p class="title">Onboarding</p></div>
    <div class="sec-content">{sec5_fields}</div>
  </section>

  <section class="section">
    <div class="sec-label"><p class="title">Emotional Register</p></div>
    <div class="sec-content">{sec6_fields}</div>
  </section>

  {sources_section}

  <div class="footer">
    <div class="footer-left">Akashic v0</div>
    <div class="footer-right">Implicit spec generated from blind navigation</div>
  </div>

<script>
(function() {{
  let popup = null;
  let overlay = null;
  const isTouch = 'ontouchstart' in window || navigator.maxTouchPoints > 0;
  function clamp(a) {{
    if (!popup) return;
    popup.classList.remove('below');
    popup.style.left = '';
    popup.style.transform = '';
    const r = popup.getBoundingClientRect();
    if (r.top < 0) popup.classList.add('below');
    const r2 = popup.getBoundingClientRect();
    if (r2.left < 8) {{
      popup.style.left = '0';
      popup.style.transform = 'translateX(' + (8 - r2.left) + 'px)';
      popup.style.setProperty('--arrow-left', (a.getBoundingClientRect().left - popup.getBoundingClientRect().left + a.offsetWidth / 2) + 'px');
    }} else if (r2.right > window.innerWidth - 8) {{
      const shift = r2.right - window.innerWidth + 8;
      popup.style.left = '0';
      popup.style.transform = 'translateX(-' + (r2.width / 2 + shift) + 'px)';
      popup.style.setProperty('--arrow-left', (a.getBoundingClientRect().left - popup.getBoundingClientRect().left + a.offsetWidth / 2) + 'px');
    }}
    popup.style.opacity = '1';
  }}
  function show(a) {{
    hide();
    const detail = a.getAttribute('data-detail');
    if (!detail) return;
    popup = document.createElement('span');
    popup.className = 'cite-popup';
    popup.style.opacity = '0';
    popup.textContent = detail;
    const thumb = a.getAttribute('data-thumb');
    if (thumb) {{
      const img = document.createElement('img');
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
    }} else {{
      clamp(a);
    }}
  }}
  function hide() {{
    if (overlay) {{ overlay.remove(); overlay = null; }}
    if (popup) {{ popup.remove(); popup = null; }}
  }}
  document.addEventListener('pointerenter', function(e) {{
    if (isTouch) return;
    const a = e.target.closest('.cite a');
    if (a) show(a);
  }}, true);
  document.addEventListener('pointerleave', function(e) {{
    if (isTouch) return;
    if (e.target.closest('.cite a')) hide();
  }}, true);
  document.addEventListener('click', function(e) {{
    if (!isTouch) return;
    const a = e.target.closest('.cite a');
    if (a) {{
      e.preventDefault();
      const cite = a.closest('.cite');
      if (popup && popup.parentElement === cite) {{
        hide();
      }} else {{
        show(a);
      }}
    }}
  }}, true);
}})();
</script>
</body>
</html>"""


def _html_escape(text: str) -> str:
    """Escape HTML special characters."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


_CITE_RE = re.compile(r"\[(\d+)\]")


def _build_thumb_map(sources: list, screenshot_paths: list[str]) -> dict[int, str]:
    """Map citation number → relative screenshot path using LLM-assigned screenshot numbers.

    Each screenshot appears at most once — the first source referencing it wins.
    """
    result: dict[int, str] = {}
    used: set[int] = set()
    for i, src in enumerate(sources, 1):
        ss_num = getattr(src, "screenshot", None)
        if ss_num and 1 <= ss_num <= len(screenshot_paths) and ss_num not in used:
            used.add(ss_num)
            fname = Path(screenshot_paths[ss_num - 1]).name
            result[i] = f"screenshots/{fname}"
    return result


def _cite(text: str, sources: list | None = None, thumb_citations: dict[int, str] | None = None) -> str:
    """Convert [N] citation markers to superscript links with popover data."""
    tc = thumb_citations or {}

    def _repl(m: re.Match) -> str:
        n = int(m.group(1))
        if sources and 1 <= n <= len(sources):
            src = sources[n - 1]
            detail_attr = _html_escape(src.detail).replace("'", "&#39;")
            href = _html_escape(src.url) if src.url else f"#src-{n}"
            target = ' target="_blank" rel="noopener"' if src.url else ''
            thumb = tc.get(n, "")
            thumb_attr = f" data-thumb='{_html_escape(thumb)}'" if thumb else ""
            icon = "▣" if thumb else ""
            return (
                f'<sup class="cite">'
                f'<a href="{href}"{target} data-detail=\'{detail_attr}\'{thumb_attr}>[{icon}{n}]</a>'
                f'</sup>'
            )
        return f'<sup class="cite"><a href="#src-{n}">[{n}]</a></sup>'
    return _CITE_RE.sub(_repl, text)


def _html_field(label: str, value: str, note: str = "") -> str:
    parts = ['<div class="field">']
    if label:
        parts.append(f'  <div class="field-label">{_html_escape(label)}</div>')
    parts.append(f'  <div class="field-value">{value}')
    if note:
        parts.append(f'    <div class="field-note">{_html_escape(note)}</div>')
    parts.append("  </div>")
    parts.append("</div>")
    return "\n".join(parts)


def _html_flags(flags: list[str]) -> str:
    if not flags:
        return ""
    items = "".join(
        f'<div class="flag">⚠ {_html_escape(f.lstrip("⚠ ").strip())}</div>'
        for f in flags
    )
    return f'<div class="flags">{items}</div>'


def render_html_report(spec: ImplicitSpec, meta: ScanMeta, screenshot_paths: list[str] | None = None) -> str:
    """Render a standalone HTML report in a clean typographic style."""
    from urllib.parse import urlparse

    host = urlparse(meta.target_url).hostname or meta.target_url

    # §1 Product Identity
    sec1 = _html_field("JTBD", _html_escape(spec.product_identity.jtbd))
    sec1 += _html_field("Description", _html_escape(spec.product_identity.description))
    if spec.product_identity.anti_goals:
        items = "".join(f"<li>{_html_escape(g)}</li>" for g in spec.product_identity.anti_goals)
        sec1 += _html_field("Anti-Goals", f'<ul class="items">{items}</ul>')
    sec1 += _html_flags(spec.product_identity.flags)

    # §2 Target User
    sec2 = _html_field("Role", _html_escape(spec.target_user.role))
    if spec.target_user.work_context:
        sec2 += _html_field("Work Context", _html_escape(spec.target_user.work_context))
    sec2 += _html_field("Tech Level", _html_escape(spec.target_user.tech_level))
    sec2 += _html_field("Domain", _html_escape(spec.target_user.domain))
    if spec.target_user.reading_level:
        sec2 += _html_field("Reading Level", _html_escape(spec.target_user.reading_level))
    if spec.target_user.terms_recognized:
        sec2 += _html_field("Terms Recognized", _html_escape(", ".join(spec.target_user.terms_recognized[:10])))
    if spec.target_user.terms_present:
        sec2 += _html_field("Terms Present", _html_escape(", ".join(spec.target_user.terms_present[:10])))
    sec2 += _html_flags(spec.target_user.flags)

    # §3 Value Hierarchy
    sec3 = _html_field("Value Prop", _html_escape(spec.value_hierarchy.value_prop))
    if spec.value_hierarchy.per_page:
        rows = "<tr><th>Page</th><th>Primary Element</th><th>User Action</th></tr>"
        for p in spec.value_hierarchy.per_page:
            rows += f"<tr><td>{_html_escape(p.page)}</td><td>{_html_escape(p.primary_element)}</td><td>{_html_escape(p.user_action)}</td></tr>"
        sec3 += _html_field("Per-Page", f'<table class="stack">{rows}</table>')
    if spec.value_hierarchy.feature_stack:
        rows = "<tr><th>Feature</th><th>Prominence</th><th>Clicks</th><th>Kano</th></tr>"
        for f in spec.value_hierarchy.feature_stack:
            clicks = str(f.clicks_from_home) if f.clicks_from_home is not None else "?"
            kano = _html_escape(f.kano) if f.kano else ""
            rows += f"<tr><td>{_html_escape(f.feature)}</td><td>{_html_escape(f.prominence)}</td><td>{clicks}</td><td>{kano}</td></tr>"
        sec3 += _html_field("Feature Stack", f'<table class="stack">{rows}</table>')
    if spec.value_hierarchy.color_semantics:
        c_rows = "<tr><th>Color</th><th>Meaning</th></tr>"
        for c, m in spec.value_hierarchy.color_semantics.items():
            swatch = f'<span class="swatch" style="background:{_html_escape(c)}"></span> '
            c_rows += f"<tr><td>{swatch}{_html_escape(c)}</td><td>{_html_escape(m)}</td></tr>"
        sec3 += _html_field("Colors", f'<table class="stack">{c_rows}</table>')
    sec3 += _html_flags(spec.value_hierarchy.flags)

    # §4 Workflows
    sec4 = ""
    for j in spec.workflows.journeys[:3]:
        steps = " → ".join(j.steps) if j.steps else ""
        sec4 += '<div class="journey">'
        sec4 += f'<div class="journey-name">{_html_escape(j.name)}</div>'
        if steps:
            sec4 += f'<div class="journey-steps">{_html_escape(steps)}</div>'
        if j.success_state:
            sec4 += f'<div class="journey-success">→ {_html_escape(j.success_state)}</div>'
        sec4 += "</div>"
    if spec.workflows.cog_walkthrough:
        cw = '<div class="cw">'
        cw += '<div class="wh">Step</div><div class="wh">Try</div><div class="wh">See</div><div class="wh">Link</div><div class="wh">Progress</div>'
        for step in spec.workflows.cog_walkthrough:
            cls = {"Pass": "pass", "Friction": "friction", "Fail": "fail"}
            cw += f'<div>{_html_escape(step.step)}</div>'
            cw += f'<div class="{cls.get(step.will_try, "")}">{_html_escape(step.will_try)}</div>'
            cw += f'<div class="{cls.get(step.will_notice, "")}">{_html_escape(step.will_notice)}</div>'
            cw += f'<div class="{cls.get(step.will_connect, "")}">{_html_escape(step.will_connect)}</div>'
            cw += f'<div class="{cls.get(step.will_see_progress, "")}">{_html_escape(step.will_see_progress)}</div>'
            if step.reason:
                cw += f'<div class="cw-reason" style="grid-column: 1 / -1; font-size: 12px; opacity: 0.6; padding: 0 0 6px 12px;">{_html_escape(step.reason)}</div>'
        cw += "</div>"
        sec4 += _html_field("Cognitive Walkthrough", cw)
    if spec.workflows.friction_map:
        rows = "<tr><th>Step</th><th>Friction</th></tr>"
        for s, l in spec.workflows.friction_map.items():
            rows += f"<tr><td>{_html_escape(s)}</td><td>{_html_escape(l)}</td></tr>"
        sec4 += _html_field("Friction Map", f'<table class="stack">{rows}</table>')
    sec4 += _html_flags(spec.workflows.flags)

    # §5 Onboarding
    sec5 = _html_field("First Minute", _html_escape(spec.onboarding.first_minute))
    ttv = spec.onboarding.time_to_value
    if spec.onboarding.time_to_value_clicks is not None:
        ttv += f" ({spec.onboarding.time_to_value_clicks} clicks)"
    sec5 += _html_field("Time to Value", _html_escape(ttv))
    if spec.onboarding.assessment:
        sec5 += _html_field("Assessment", _html_escape(spec.onboarding.assessment))
    sec5 += _html_flags(spec.onboarding.flags)

    # §6 Emotional Register
    sec6 = _html_field("Primary Emotion", _html_escape(spec.emotional_register.primary_emotion))
    if spec.emotional_register.feels_like:
        sec6 += _html_field("Feels Like", _html_escape(spec.emotional_register.feels_like))
    if spec.emotional_register.does_not_feel_like:
        sec6 += _html_field("Does Not Feel Like", _html_escape(spec.emotional_register.does_not_feel_like))
    sec6 += _html_flags(spec.emotional_register.flags)

    # Apply citation markers [N] → superscript links with popover data
    src_list = spec.sources or []
    thumb_citations = _build_thumb_map(src_list, screenshot_paths or []) if screenshot_paths else {}
    sec1, sec2, sec3, sec4, sec5, sec6 = (
        _cite(s, src_list, thumb_citations) for s in (sec1, sec2, sec3, sec4, sec5, sec6)
    )

    # Sources section
    sources_html = ""
    if spec.sources:
        items = ""
        for i, src in enumerate(spec.sources, 1):
            detail = _html_escape(src.detail)
            url_part = f' <span class="src-url">{_html_escape(src.url)}</span>' if src.url else ""
            items += f'<li id="src-{i}">{detail}{url_part}</li>'
        sources_html = (
            '<hr class="divider">'
            '<section class="section">'
            '<div class="sec-label"><p class="title">Sources</p></div>'
            f'<div class="sec-content"><div class="sources"><ol>{items}</ol></div></div>'
            '</section>'
        )

    return _HTML_TEMPLATE.format(
        target_host=_html_escape(host),
        target_url=_html_escape(meta.target_url),
        persona=_html_escape(meta.persona),
        timestamp=_html_escape(meta.timestamp),
        total_steps=meta.total_steps,
        screenshots_taken=meta.screenshots_taken,
        sec1_fields=sec1,
        sec2_fields=sec2,
        sec3_fields=sec3,
        sec4_fields=sec4,
        sec5_fields=sec5,
        sec6_fields=sec6,
        sources_section=sources_html,
    )
