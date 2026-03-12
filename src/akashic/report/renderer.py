"""Render scan results as Rich CLI output and standalone HTML report."""

from __future__ import annotations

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
        console.print(f"                    [yellow]⚠ {flag}[/yellow]")


# ── HTML report ─────────────────────────────────────────────────────────

_HTML_TEMPLATE = """\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Akashic — Implicit Spec</title>
<style>
  :root {{
    --bg: #0d1117; --surface: #161b22; --border: #30363d;
    --text: #e6edf3; --text-muted: #8b949e;
    --green: #3fb950; --red: #f85149; --yellow: #d29922; --accent: #bc8cff; --cyan: #79c0ff;
  }}
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{
    font-family: 'SF Mono','Cascadia Code','Fira Code','JetBrains Mono',monospace;
    background: var(--bg); color: var(--text); line-height: 1.6; padding: 24px 32px;
  }}
  .container {{ max-width: 960px; margin: 0 auto; }}
  .header {{ display: flex; align-items: center; justify-content: space-between; margin-bottom: 20px; }}
  .header h1 {{ font-size: 18px; font-weight: 600; }}
  .header h1 span {{ color: var(--accent); }}
  .meta {{ display: flex; gap: 16px; font-size: 11px; color: var(--text-muted); }}
  .meta strong {{ color: var(--text); }}
  .banner {{
    background: var(--surface); border: 1px solid var(--border); border-radius: 10px;
    padding: 14px 20px; margin-bottom: 20px; display: flex; align-items: center; gap: 16px;
  }}
  .banner-icon {{ font-size: 28px; flex-shrink: 0; }}
  .banner-text .headline {{ font-size: 13px; font-weight: 600; color: var(--accent); }}
  .banner-text .sub {{ font-size: 11px; color: var(--text-muted); }}
  .spec {{
    border: 1px solid var(--border); border-radius: 10px; overflow: hidden; margin-bottom: 16px;
  }}
  .sec-hdr {{
    background: rgba(188,140,255,0.06); padding: 8px 16px;
    font-weight: 600; font-size: 12px; color: var(--accent);
    border-bottom: 1px solid var(--border);
  }}
  .field {{
    display: grid; grid-template-columns: 160px 1fr;
    border-bottom: 1px solid var(--border);
  }}
  .field:last-child {{ border-bottom: none; }}
  .field-label {{
    padding: 6px 16px; font-size: 10px; color: var(--text-muted);
    font-weight: 500; padding-top: 8px;
  }}
  .field-value {{ padding: 6px 16px; font-size: 12px; }}
  .val {{ color: var(--text); }}
  .val-note {{ font-size: 10px; color: var(--text-muted); margin-top: 2px; }}
  .flag {{ color: var(--yellow); font-size: 11px; margin-top: 4px; }}
  .list {{ list-style: none; }}
  .list li::before {{ content: '·'; color: var(--text-muted); margin-right: 6px; }}
  .stack {{ width: 100%; font-size: 11px; border-spacing: 0; }}
  .stack td {{ padding: 3px 8px; border-bottom: 1px solid var(--border); }}
  .stack tr:last-child td {{ border-bottom: none; }}
  .stack .sh {{ font-weight: 600; color: var(--text-muted); text-transform: uppercase; font-size: 9px; }}
  .cw {{ display: grid; grid-template-columns: 1fr auto auto auto auto; gap: 0; font-size: 10px; }}
  .cw > div {{ padding: 3px 6px; border-bottom: 1px solid var(--border); }}
  .cw .wh {{ font-weight: 600; color: var(--text-muted); text-transform: uppercase; font-size: 8px; }}
  .p {{ color: var(--green); }} .f {{ color: var(--yellow); }} .x {{ color: var(--red); }}
  .footer {{
    margin-top: 24px; padding-top: 12px; border-top: 1px solid var(--border);
    font-size: 10px; color: var(--text-muted); display: flex; justify-content: space-between;
  }}
</style>
</head>
<body>
<div class="container">

  <div class="header">
    <h1><span>◈</span> Akashic Implicit Spec</h1>
    <div class="meta">
      <div><strong>{target_host}</strong></div>
      <div>Persona: <strong>{persona}</strong></div>
      <div>{timestamp}</div>
    </div>
  </div>

  <div class="banner">
    <div class="banner-icon">🔍</div>
    <div class="banner-text">
      <div class="headline">This is what your product communicates to {persona}</div>
      <div class="sub">Bot navigated {target_url} as a first-time {persona}. \
Explored {total_steps} actions, {screenshots_taken} screenshots.</div>
    </div>
  </div>

  <!-- §1 Product Identity -->
  <div class="spec">
    <div class="sec-hdr">§1 Product Identity</div>
    {sec1_fields}
  </div>

  <!-- §2 Target User -->
  <div class="spec">
    <div class="sec-hdr">§2 Target User</div>
    {sec2_fields}
  </div>

  <!-- §3 Value Hierarchy -->
  <div class="spec">
    <div class="sec-hdr">§3 Value &amp; Information Hierarchy</div>
    {sec3_fields}
  </div>

  <!-- §4 Workflows -->
  <div class="spec">
    <div class="sec-hdr">§4 Workflows</div>
    {sec4_fields}
  </div>

  <!-- §5 Onboarding -->
  <div class="spec">
    <div class="sec-hdr">§5 Onboarding</div>
    {sec5_fields}
  </div>

  <!-- §6 Emotional Register -->
  <div class="spec">
    <div class="sec-hdr">§6 Emotional Register</div>
    {sec6_fields}
  </div>

  <div class="footer">
    <span>Akashic v0 · Implicit spec generated from blind navigation</span>
    <span>{total_steps} actions · {screenshots_taken} screenshots</span>
  </div>
</div>
</body>
</html>"""


def _html_escape(text: str) -> str:
    """Escape HTML special characters."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _html_field(label: str, value: str, note: str = "") -> str:
    parts = [
        '<div class="field">',
        f'  <div class="field-label">{_html_escape(label)}</div>',
        f'  <div class="field-value val">{value}',
    ]
    if note:
        parts.append(f'    <div class="val-note">{_html_escape(note)}</div>')
    parts.append("  </div>")
    parts.append("</div>")
    return "\n".join(parts)


def _html_flags(flags: list[str]) -> str:
    return "".join(f'<div class="flag">⚠ {_html_escape(f)}</div>' for f in flags)


def render_html_report(spec: ImplicitSpec, meta: ScanMeta) -> str:
    """Render a standalone HTML report matching the mockup design."""
    from urllib.parse import urlparse

    host = urlparse(meta.target_url).hostname or meta.target_url

    # §1
    sec1 = _html_field("Core JTBD", _html_escape(spec.product_identity.jtbd))
    sec1 += _html_field("Description", _html_escape(spec.product_identity.description))
    if spec.product_identity.anti_goals:
        items = "".join(f"<li>{_html_escape(g)}</li>" for g in spec.product_identity.anti_goals)
        sec1 += _html_field("Anti-Goals", f'<ul class="list">{items}</ul>')
    sec1 += _html_flags(spec.product_identity.flags)

    # §2
    sec2 = _html_field(
        "Primary Persona",
        f"<strong>Role:</strong> {_html_escape(spec.target_user.role)}<br>"
        f"<strong>Tech level:</strong> <em>{_html_escape(spec.target_user.tech_level)}</em><br>"
        f"<strong>Domain:</strong> {_html_escape(spec.target_user.domain)}",
    )
    if spec.target_user.terms_present:
        sec2 += _html_field(
            "Terminology",
            f"<strong>Terms present:</strong> {_html_escape(', '.join(spec.target_user.terms_present[:10]))}",
        )
    sec2 += _html_flags(spec.target_user.flags)

    # §3
    sec3 = _html_field("Value Prop", _html_escape(spec.value_hierarchy.value_prop))
    if spec.value_hierarchy.per_page:
        rows = '<tr><td class="sh">Page</td><td class="sh">Primary Element</td><td class="sh">User Action</td></tr>'
        for p in spec.value_hierarchy.per_page:
            rows += f"<tr><td>{_html_escape(p.page)}</td><td>{_html_escape(p.primary_element)}</td><td>{_html_escape(p.user_action)}</td></tr>"
        sec3 += _html_field("Per-Page Check", f'<table class="stack">{rows}</table>')
    if spec.value_hierarchy.feature_stack:
        rows = '<tr><td class="sh">Feature</td><td class="sh">Prominence</td><td class="sh">Clicks</td></tr>'
        for f in spec.value_hierarchy.feature_stack:
            clicks = str(f.clicks_from_home) if f.clicks_from_home is not None else "?"
            rows += f"<tr><td>{_html_escape(f.feature)}</td><td>{_html_escape(f.prominence)}</td><td>{clicks}</td></tr>"
        sec3 += _html_field("Feature Priority", f'<table class="stack">{rows}</table>')
    if spec.value_hierarchy.color_semantics:
        parts = "<br>".join(f"{_html_escape(c)} = {_html_escape(m)}" for c, m in spec.value_hierarchy.color_semantics.items())
        sec3 += _html_field("Color Semantics", parts)
    sec3 += _html_flags(spec.value_hierarchy.flags)

    # §4
    sec4 = ""
    for i, j in enumerate(spec.workflows.journeys[:3], 1):
        steps = " → ".join(j.steps) if j.steps else ""
        sec4 += _html_field(
            f"Journey {i}",
            f"<strong>{_html_escape(j.name)}</strong><br>{_html_escape(steps)}"
            + (f'<div class="val-note">Success: {_html_escape(j.success_state)}</div>' if j.success_state else ""),
        )
    if spec.workflows.cog_walkthrough:
        cw = '<div class="cw"><div class="wh">Step</div><div class="wh">Try</div><div class="wh">See</div><div class="wh">Link</div><div class="wh">Prog</div>'
        for step in spec.workflows.cog_walkthrough:
            cls_try = "p" if step.will_try == "Pass" else ("f" if step.will_try == "Friction" else "x")
            cls_see = "p" if step.will_notice == "Pass" else ("f" if step.will_notice == "Friction" else "x")
            cls_link = "p" if step.will_connect == "Pass" else ("f" if step.will_connect == "Friction" else "x")
            cls_prog = "p" if step.will_see_progress == "Pass" else ("f" if step.will_see_progress == "Friction" else "x")
            cw += f'<div>{_html_escape(step.step)}</div>'
            cw += f'<div class="{cls_try}">{_html_escape(step.will_try)}</div>'
            cw += f'<div class="{cls_see}">{_html_escape(step.will_notice)}</div>'
            cw += f'<div class="{cls_link}">{_html_escape(step.will_connect)}</div>'
            cw += f'<div class="{cls_prog}">{_html_escape(step.will_see_progress)}</div>'
        cw += "</div>"
        sec4 += _html_field("Cog. Walkthrough", cw)
    if spec.workflows.friction_map:
        items = "".join(f"<li>{_html_escape(s)}: {_html_escape(l)}</li>" for s, l in spec.workflows.friction_map.items())
        sec4 += _html_field("Friction Map", f'<ul class="list">{items}</ul>')
    sec4 += _html_flags(spec.workflows.flags)

    # §5
    sec5 = _html_field("First Minute", _html_escape(spec.onboarding.first_minute))
    ttv = spec.onboarding.time_to_value
    if spec.onboarding.time_to_value_clicks is not None:
        ttv += f", {spec.onboarding.time_to_value_clicks} clicks"
    sec5 += _html_field("Time-to-Value", _html_escape(ttv))
    if spec.onboarding.assessment:
        sec5 += _html_field("Assessment", _html_escape(spec.onboarding.assessment))
    sec5 += _html_flags(spec.onboarding.flags)

    # §6
    sec6 = _html_field(
        "Emotion",
        f"<strong>Primary:</strong> <em>{_html_escape(spec.emotional_register.primary_emotion)}</em><br>"
        f"<strong>Feels like:</strong> {_html_escape(spec.emotional_register.feels_like)}<br>"
        f"<strong>Does NOT feel like:</strong> {_html_escape(spec.emotional_register.does_not_feel_like)}",
    )
    sec6 += _html_flags(spec.emotional_register.flags)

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
    )
