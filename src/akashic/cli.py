"""Akashic CLI — entry point for all commands."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import typer
from rich.console import Console

from akashic.config import ScanConfig

app = typer.Typer(
    name="akashic",
    help="◈ Akashic — See what your product actually communicates.",
    add_completion=False,
    no_args_is_help=True,
)
console = Console()


def _sanitize_hostname(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.hostname or "unknown"
    return host.replace(".", "-")


def _validate_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise typer.BadParameter(f"URL must be http or https, got: {parsed.scheme or 'none'}")
    if not parsed.hostname:
        raise typer.BadParameter("URL must have a hostname")
    return url


@app.command()
def scan(
    url: Optional[str] = typer.Argument(None, help="URL of the web app to scan"),
    output: Optional[str] = typer.Option(
        None, "--output", "-o",
        help="Override output directory (default: /scans)",
    ),
    port: int = typer.Option(4040, "--port", help="Report server port"),
    no_report: bool = typer.Option(False, "--no-report", help="Skip starting the report server"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show detailed progress"),
    resume: Optional[str] = typer.Option(
        None, "--resume",
        help="Resume synthesis from a previous scan directory (skips recon and exploration)",
    ),
    instruction: Optional[str] = typer.Option(
        None, "--instruction", "-i",
        help="Extra instruction for the exploration agent (e.g. \"try the recorder at /new\")",
    ),
    use_fake_ui_for_media_stream: bool = typer.Option(
        True, "--use-fake-ui-for-media-stream/--no-use-fake-ui-for-media-stream",
        help="Pass --use-fake-ui-for-media-stream to Chromium (auto-accepts camera/mic prompts)",
    ),
    use_fake_device_for_media_stream: bool = typer.Option(
        True, "--use-fake-device-for-media-stream/--no-use-fake-device-for-media-stream",
        help="Pass --use-fake-device-for-media-stream to Chromium (provides a synthetic test-card stream)",
    ),
    headed: bool = typer.Option(
        False, "--headed",
        help="Show the browser window on screen (disable headless mode) for debugging",
    ),
    cli_report: bool = typer.Option(
        False, "--cli-report",
        help="Print the spec report to the terminal",
    ),
    cli_diff: bool = typer.Option(
        False, "--cli-diff",
        help="Print the diff report JSON to the terminal",
    ),
    debug: bool = typer.Option(
        False, "--debug",
        help="Log all tool inputs and outputs to stderr for debugging",
    ),
    spec: Optional[str] = typer.Option(
        None, "--spec",
        help="Path to an existing product spec document (any format) to diff against the product reality",
    ),
) -> None:
    """Scan a web app and document its product reality."""
    if resume:
        _resume_synthesis(resume, port=port, no_report=no_report, cli_report=cli_report, cli_diff=cli_diff)
        return

    if not url:
        console.print("[red]Error:[/red] URL is required (or use --resume).")
        raise typer.Exit(1)

    url = _validate_url(url)

    if debug:
        import logging
        logging.basicConfig(
            level=logging.DEBUG,
            format="%(name)s %(message)s",
            stream=__import__("sys").stderr,
        )

    config = ScanConfig.from_env_and_args(
        target_url=url,
        output_dir=output,
        report_port=port,
        verbose=verbose,
        debug=debug,
        extra_instruction=instruction,
        fake_ui_for_media_stream=use_fake_ui_for_media_stream,
        fake_device_for_media_stream=use_fake_device_for_media_stream,
        headless=not headed,
    )

    if not config.llm_api_key:
        console.print(
            "[red]Error:[/red] AKASHIC_LLM_API_KEY not set. "
            "Add it to your .env file or environment.",
        )
        raise typer.Exit(1)

    # Read spec file if provided
    spec_text: str | None = None
    if spec:
        spec_path = Path(spec).expanduser()
        if not spec_path.exists():
            console.print(f"[red]Error:[/red] Spec file not found: {spec_path}")
            raise typer.Exit(1)
        spec_text = spec_path.read_text()
        if not spec_text.strip():
            console.print(f"[red]Error:[/red] Spec file is empty: {spec_path}")
            raise typer.Exit(1)

    # Create scan output directory
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%S")
    hostname = _sanitize_hostname(url)
    persona_slug = config.persona.lower().replace(" ", "-")[:20]
    scan_dir = Path(config.output_dir) / f"{timestamp}_{hostname}_{persona_slug}"
    scan_dir.mkdir(parents=True, exist_ok=True)
    (scan_dir / "screenshots").mkdir(exist_ok=True)

    console.print()
    console.print("[bold]◈ Akashic v0[/bold] — Align your product and engineering organizations.")
    console.print()
    console.print(f"  Scanning [bold]{url}[/bold] ...")

    start = time.time()
    result = asyncio.run(_run_scan(config, scan_dir, scan_start=start, spec_text=spec_text))
    elapsed = time.time() - start

    console.print(f"  [dim]Done in {elapsed:.0f}s[/dim]")
    console.print()

    if cli_report:
        from akashic.report.renderer import render_cli_output
        render_cli_output(result, console)

    if cli_diff and result.get("spec_diff") is not None:
        console.print(result["spec_diff"].model_dump_json(indent=2))

    if not no_report:
        console.print()
        console.print(f"  Full report → [link=http://localhost:{port}/report]http://localhost:{port}/report[/link]")
        if result.get("spec_diff") is not None:
            console.print(f"  Diff report → [link=http://localhost:{port}/diff]http://localhost:{port}/diff[/link]")
        console.print(f"  Rerun with a twist → [dim]akashic scan {url} --instruction \"behave like a total noob\"[/dim]")
        console.print()

        from akashic.report.server import serve_report
        serve_report(scan_dir, port)


def _resume_synthesis(scan_dir_path: str, port: int, no_report: bool, cli_report: bool = False, cli_diff: bool = False) -> None:
    """Re-run synthesis on a previously completed exploration."""
    from akashic.models import ScanMeta, SiteMap
    from akashic.config import ScanConfig

    scan_dir = Path(scan_dir_path).expanduser()
    if not scan_dir.exists():
        console.print(f"[red]Error:[/red] Scan directory not found: {scan_dir}")
        raise typer.Exit(1)

    transcript_file = scan_dir / "exploration_transcript.txt"
    site_map_file = scan_dir / "site_map.json"
    meta_file = scan_dir / "scan_meta.json"

    for f in (transcript_file, site_map_file):
        if not f.exists():
            console.print(f"[red]Error:[/red] Missing required file: {f.name} — was this scan completed?")
            raise typer.Exit(1)

    site_map = SiteMap.model_validate_json(site_map_file.read_text())
    exploration_transcript = transcript_file.read_text()

    if meta_file.exists():
        meta = ScanMeta.model_validate_json(meta_file.read_text())
        target_url = meta.target_url
    else:
        # Infer from site map
        target_url = site_map.root_url

    config = ScanConfig.from_env_and_args(
        target_url=target_url,
        report_port=port,
    )
    if not config.llm_api_key:
        console.print("[red]Error:[/red] AKASHIC_LLM_API_KEY not set.")
        raise typer.Exit(1)

    console.print()
    console.print("[bold]◈ Akashic v0[/bold] — Resuming synthesis")
    console.print(f"  Scan dir: [dim]{scan_dir}[/dim]")
    console.print()

    result = asyncio.run(_run_synthesis_only(config, site_map, exploration_transcript, scan_dir))

    if cli_report:
        from akashic.report.renderer import render_cli_output
        render_cli_output(result, console)

    if cli_diff and result.get("spec_diff") is not None:
        console.print(result["spec_diff"].model_dump_json(indent=2))

    if not no_report:
        console.print()
        console.print(f"  Full report → [link=http://localhost:{port}/report]http://localhost:{port}/report[/link]")
        console.print()
        from akashic.report.server import serve_report
        serve_report(scan_dir, port)


async def _run_synthesis_only(
    config: ScanConfig,
    site_map,
    exploration_transcript: str,
    scan_dir: Path,
) -> dict:
    """Run only the synthesis phase using pre-saved exploration data."""
    from akashic.spec.synthesizer import synthesize_spec
    from akashic.models import ScanMeta
    import json

    meta_file = scan_dir / "scan_meta.json"
    if meta_file.exists():
        meta = ScanMeta.model_validate_json(meta_file.read_text())
    else:
        # Build meta from config + exploration log
        from datetime import datetime, timezone
        from akashic.models import ExplorationLog
        total_steps = 0
        screenshots_taken = 0
        log_file = scan_dir / "exploration_log.json"
        if log_file.exists():
            log = ExplorationLog.model_validate_json(log_file.read_text())
            total_steps = log.total_steps
            screenshots_taken = log.screenshots_taken
        meta = ScanMeta(
            timestamp=scan_dir.name.split("_")[0],
            target_url=config.target_url,
            persona=config.persona,
            persona_description=config.persona_description,
            model=config.llm_model,
            total_steps=total_steps,
            screenshots_taken=screenshots_taken,
            scan_dir=str(scan_dir),
        )

    console.print("  ├─ [dim]synthesis: generating spec[/dim]")

    # Rebuild screenshot_data from disk for multimodal synthesis
    import base64
    screenshot_data: list[dict] = []
    screenshots_dir = scan_dir / "screenshots"
    if screenshots_dir.exists():
        for img_file in sorted(screenshots_dir.glob("*.png"))[:5]:
            b64 = base64.standard_b64encode(img_file.read_bytes()).decode("ascii")
            screenshot_data.append({
                "type": "base64",
                "media_type": "image/png",
                "data": b64,
                "_path": str(img_file),
            })

    implicit_spec, screenshot_paths = await synthesize_spec(
        config=config,
        site_map=site_map,
        exploration_transcript=exploration_transcript,
        screenshots_dir=scan_dir / "screenshots",
        screenshot_data=screenshot_data or None,
    )

    (scan_dir / "implicit_spec.json").write_text(implicit_spec.model_dump_json(indent=2))

    from akashic.report.renderer import render_html_report

    html = render_html_report(implicit_spec, meta, screenshot_paths=screenshot_paths)
    (scan_dir / "report.html").write_text(html)

    console.print("  └─ [dim]done[/dim]")

    return {"spec": implicit_spec, "meta": meta, "site_map": site_map}


async def _run_scan(
    config: ScanConfig,
    scan_dir: Path,
    scan_start: float = 0.0,
    spec_text: str | None = None,
) -> dict:
    """Run the full scan pipeline: auth → recon → explore → synthesize → (format spec)."""
    from akashic.agent.explorer import run_exploration
    from akashic.spec.synthesizer import synthesize_spec
    from akashic.models import ScanMeta

    # Phase 1+2: browser launch, auth, recon (post-auth), then exploration
    console.print("  ├─ [dim]agent: launching browser (auth → recon → explore)[/dim]")

    def _on_recon(route_count: int) -> None:
        console.print(f"  ├─ [dim]recon: {route_count} routes found (post-auth)[/dim]")

    def _on_auth_prompt() -> None:
        console.print("  │")
        console.print("  │  [bold yellow]🔑 Log in now in the browser window.[/bold yellow]")
        console.print("  │  [bold yellow]   Press ENTER here when you're done.[/bold yellow]")
        console.print("  │")

    def _on_step(step: int, max_steps: int, tool_name: str, target: str) -> None:
        label = f"{tool_name}({target[:60]}" + (")" if len(target) <= 60 else "…)")
        console.print(f"  │  [dim]step {step}/{max_steps} — {label}[/dim]")

    def _on_text(text: str) -> None:
        # Print each non-empty line of the agent's narration, indented
        for line in text.strip().splitlines():
            line = line.strip()
            if line:
                console.print(f"  │  [italic dim]{line[:120]}{'...' if len(line) > 120 else ''}[/italic dim]")

    exploration_log, exploration_transcript, site_map, screenshot_data = await run_exploration(
        config=config,
        screenshots_dir=scan_dir / "screenshots",
        on_step=_on_step,
        on_text=_on_text,
        on_recon=_on_recon,
        on_auth_prompt=_on_auth_prompt,
        scan_dir=scan_dir,
    )

    console.print(
        f"  ├─ [dim]agent: {exploration_log.total_steps} actions, "
        f"{exploration_log.screenshots_taken} screenshots[/dim]"
    )

    # Save exploration log and transcript
    (scan_dir / "exploration_log.json").write_text(
        exploration_log.model_dump_json(indent=2)
    )
    (scan_dir / "exploration_transcript.txt").write_text(exploration_transcript)

    # Phase 3: spec synthesis
    console.print("  ├─ [dim]synthesis: generating spec[/dim]")
    implicit_spec, screenshot_paths = await synthesize_spec(
        config=config,
        site_map=site_map,
        exploration_transcript=exploration_transcript,
        screenshots_dir=scan_dir / "screenshots",
        screenshot_data=screenshot_data,
    )

    # Save spec
    (scan_dir / "implicit_spec.json").write_text(
        implicit_spec.model_dump_json(indent=2)
    )

    # Format intended spec if source document was provided
    intended_spec = None
    if spec_text:
        console.print("  ├─ [dim]formatter: structuring specification[/dim]")
        from akashic.spec.formatter import format_spec
        intended_spec = await format_spec(
            spec_text=spec_text,
            api_key=config.llm_api_key,
            model=config.llm_model,
            base_url=config.llm_base_url,
        )
        (scan_dir / "intended_spec.json").write_text(
            intended_spec.model_dump_json(indent=2)
        )
        console.print("  ├─ [dim]formatter: specification saved[/dim]")

    # Diff intended vs implicit if both exist
    spec_diff = None
    if intended_spec is not None:
        from akashic.spec.differ import diff_specs, analyze_diff
        console.print("  ├─ [dim]diff: structural comparison[/dim]")
        spec_diff = diff_specs(intended=intended_spec, implicit=implicit_spec)
        console.print("  ├─ [dim]diff: holistic analysis[/dim]")
        spec_diff = await analyze_diff(
            diff=spec_diff,
            intended=intended_spec,
            implicit=implicit_spec,
            api_key=config.llm_api_key,
            model=config.llm_model,
            base_url=config.llm_base_url,
        )
        (scan_dir / "spec_diff.json").write_text(
            spec_diff.model_dump_json(indent=2)
        )
        console.print("  ├─ [dim]diff: saved[/dim]")

    # Save metadata
    meta = ScanMeta(
        timestamp=scan_dir.name.split("_")[0],
        target_url=config.target_url,
        persona=config.persona,
        persona_description=config.persona_description,
        model=config.llm_model,
        total_steps=exploration_log.total_steps,
        screenshots_taken=exploration_log.screenshots_taken,
        duration_seconds=round(time.time() - scan_start, 1),
        scan_dir=str(scan_dir),
    )
    (scan_dir / "scan_meta.json").write_text(meta.model_dump_json(indent=2))

    # Render HTML report
    from akashic.report.renderer import render_html_report

    html = render_html_report(implicit_spec, meta, screenshot_paths=screenshot_paths)
    (scan_dir / "report.html").write_text(html)

    # Render diff report if available
    if spec_diff is not None:
        from akashic.report.diff_renderer import render_diff_report
        diff_html = render_diff_report(
            spec_diff, meta,
            intended_spec=intended_spec,
            implicit_spec=implicit_spec,
            screenshot_paths=screenshot_paths,
        )
        (scan_dir / "diff_report.html").write_text(diff_html)
        console.print("  ├─ [dim]diff report: saved[/dim]")

    console.print(f"  └─ [dim]done · {len(site_map.pages)} pages · {exploration_log.total_steps} actions[/dim]")

    return {
        "spec": implicit_spec,
        "intended_spec": intended_spec,
        "spec_diff": spec_diff,
        "meta": meta,
        "site_map": site_map,
        "exploration_log": exploration_log,
    }


def _default_scans_dir() -> str:
    return "/scans" if Path("/scans").is_dir() else "scans"


@app.command()
def list_scans(
    output: Optional[str] = typer.Option(None, "--output", "-o", help="Scans directory (default: /scans in Docker, scans/ locally)"),
) -> None:
    """List previous scan results."""
    scans_dir = Path(output or _default_scans_dir())
    if not scans_dir.exists():
        console.print("[dim]No scans found.[/dim]")
        raise typer.Exit(0)

    scan_dirs = sorted(scans_dir.iterdir(), reverse=True)
    if not scan_dirs:
        console.print("[dim]No scans found.[/dim]")
        raise typer.Exit(0)

    console.print()
    console.print("[bold]◈ Akashic — Previous Scans[/bold]")
    console.print()
    for d in scan_dirs:
        if d.is_dir():
            parts = d.name.split("_", 2)
            ts = parts[0] if parts else d.name
            host = parts[1] if len(parts) > 1 else ""
            persona = parts[2] if len(parts) > 2 else ""
            console.print(f"  {ts}  [bold]{host}[/bold]  [dim]{persona}[/dim]")
    console.print()


@app.command()
def report(
    scan_id: Optional[str] = typer.Argument(None, help="Scan directory name"),
    latest: bool = typer.Option(False, "--latest", help="Serve the most recent scan"),
    output: Optional[str] = typer.Option(None, "--output", "-o", help="Scans directory (default: /scans in Docker, scans/ locally)"),
    port: int = typer.Option(4040, "--port", help="Report server port"),
) -> None:
    """Serve the HTML report for a previous scan."""
    scans_dir = Path(output or _default_scans_dir())

    if latest:
        scan_dirs = sorted(
            [d for d in scans_dir.iterdir() if d.is_dir()], reverse=True
        )
        if not scan_dirs:
            console.print("[red]No scans found.[/red]")
            raise typer.Exit(1)
        scan_dir = scan_dirs[0]
    elif scan_id:
        scan_dir = scans_dir / scan_id
    else:
        console.print("[red]Specify a scan ID or use --latest[/red]")
        raise typer.Exit(1)

    if not (scan_dir / "report.html").exists():
        console.print(f"[red]No report found in {scan_dir}[/red]")
        raise typer.Exit(1)

    console.print(f"  Serving report from [bold]{scan_dir.name}[/bold] to http://localhost:{port}/report")

    from akashic.report.server import serve_report
    serve_report(scan_dir, port)


@app.command(name="diff")
def diff_cmd(
    intended_file: str = typer.Argument(..., help="Path to the specification JSON"),
    implicit_file: str = typer.Argument(..., help="Path to the product reality JSON"),
    output: Optional[str] = typer.Option(
        None, "--output", "-o",
        help="Output path for the diff JSON (default: prints to stdout)",
    ),
) -> None:
    """Diff a specification against product reality.

    Both files should be spec JSON (as produced by `akashic scan` or
    `akashic format-spec`). Outputs a structured diff with semantic analysis
    of each field.
    """
    from akashic.models import ImplicitSpec

    intended_path = Path(intended_file).expanduser()
    implicit_path = Path(implicit_file).expanduser()
    for p in (intended_path, implicit_path):
        if not p.exists():
            console.print(f"[red]Error:[/red] File not found: {p}")
            raise typer.Exit(1)

    intended = ImplicitSpec.model_validate_json(intended_path.read_text())
    implicit = ImplicitSpec.model_validate_json(implicit_path.read_text())

    config = ScanConfig.from_env_and_args(target_url="https://placeholder.local")
    if not config.llm_api_key:
        console.print(
            "[red]Error:[/red] AKASHIC_LLM_API_KEY not set. "
            "Add it to your .env file or environment.",
        )
        raise typer.Exit(1)

    console.print()
    console.print("[bold]◈ Akashic[/bold] — Diff specs")
    console.print(f"  Specification: [dim]{intended_path}[/dim]")
    console.print(f"  Reality:       [dim]{implicit_path}[/dim]")
    console.print()

    spec_diff = asyncio.run(_run_diff(intended, implicit, config))

    diff_json = spec_diff.model_dump_json(indent=2)

    if output:
        out_path = Path(output).expanduser()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(diff_json)
        console.print(f"  └─ [dim]saved to {out_path}[/dim]")
    else:
        console.print(diff_json)

    console.print()


async def _run_diff(intended: "ImplicitSpec", implicit: "ImplicitSpec", config: ScanConfig) -> "SpecDiff":
    """Run structural diff + holistic LLM analysis."""
    from akashic.spec.differ import diff_specs, analyze_diff
    console.print("  ├─ [dim]structural diff[/dim]")
    spec_diff = diff_specs(intended=intended, implicit=implicit)
    console.print("  ├─ [dim]holistic analysis[/dim]")
    spec_diff = await analyze_diff(
        diff=spec_diff,
        intended=intended,
        implicit=implicit,
        api_key=config.llm_api_key,
        model=config.llm_model,
        base_url=config.llm_base_url,
    )
    console.print("  └─ [dim]done[/dim]")
    return spec_diff


@app.command(name="rediff")
def rediff_cmd(
    scan_dir: str = typer.Argument(..., help="Path to an existing scan directory"),
    port: int = typer.Option(4040, "--port", help="Report server port"),
    no_report: bool = typer.Option(False, "--no-report", help="Skip starting the report server"),
) -> None:
    """Re-run the diff analysis on an existing scan directory.

    Reads intended_spec.json and implicit_spec.json from the scan directory,
    re-runs the holistic diff, and overwrites spec_diff.json and diff_report.html.
    """
    from akashic.models import ImplicitSpec, ScanMeta

    scan_path = Path(scan_dir).expanduser()
    if not scan_path.exists():
        console.print(f"[red]Error:[/red] Scan directory not found: {scan_path}")
        raise typer.Exit(1)

    intended_file = scan_path / "intended_spec.json"
    implicit_file = scan_path / "implicit_spec.json"
    for f in (intended_file, implicit_file):
        if not f.exists():
            console.print(f"[red]Error:[/red] Missing {f.name} — was this scan run with --spec?")
            raise typer.Exit(1)

    intended = ImplicitSpec.model_validate_json(intended_file.read_text())
    implicit = ImplicitSpec.model_validate_json(implicit_file.read_text())

    meta_file = scan_path / "scan_meta.json"
    if not meta_file.exists():
        console.print(f"[red]Error:[/red] Missing scan_meta.json in {scan_path}")
        raise typer.Exit(1)
    meta = ScanMeta.model_validate_json(meta_file.read_text())

    config = ScanConfig.from_env_and_args(target_url=meta.target_url)
    if not config.llm_api_key:
        console.print(
            "[red]Error:[/red] AKASHIC_LLM_API_KEY not set. "
            "Add it to your .env file or environment.",
        )
        raise typer.Exit(1)

    console.print()
    console.print("[bold]◈ Akashic[/bold] — Rediff")
    console.print(f"  Scan: [dim]{scan_path}[/dim]")
    console.print()

    spec_diff = asyncio.run(_run_diff(intended, implicit, config))

    (scan_path / "spec_diff.json").write_text(spec_diff.model_dump_json(indent=2))

    from akashic.report.diff_renderer import render_diff_report
    screenshots = sorted(str(p) for p in (scan_path / "screenshots").glob("*.png"))
    diff_html = render_diff_report(
        spec_diff, meta,
        intended_spec=intended,
        implicit_spec=implicit,
        screenshot_paths=screenshots,
    )
    (scan_path / "diff_report.html").write_text(diff_html)
    console.print(f"  ├─ [dim]diff report: saved[/dim]")

    if not no_report:
        console.print()
        console.print(f"  Diff report → [link=http://localhost:{port}/diff]http://localhost:{port}/diff[/link]")
        console.print()
        from akashic.report.server import serve_report
        serve_report(scan_path, port)


@app.command(name="format-spec")
def format_spec_cmd(
    spec_file: str = typer.Argument(..., help="Path to an existing product spec document (any format)"),
    output: Optional[str] = typer.Option(
        None, "--output", "-o",
        help="Output path for the formatted spec JSON (default: prints to stdout)",
    ),
) -> None:
    """Adapt an existing product spec into the standard Akashic template.

    Takes any spec document (PRD, bullet points, Notion export, etc.) and
    reshapes it into the structured JSON template used for diffing against
    product reality.
    """
    spec_path = Path(spec_file).expanduser()
    if not spec_path.exists():
        console.print(f"[red]Error:[/red] Spec file not found: {spec_path}")
        raise typer.Exit(1)

    spec_text = spec_path.read_text()
    if not spec_text.strip():
        console.print(f"[red]Error:[/red] Spec file is empty: {spec_path}")
        raise typer.Exit(1)

    from akashic.config import ScanConfig
    config = ScanConfig.from_env_and_args(target_url="https://placeholder.local")
    if not config.llm_api_key:
        console.print(
            "[red]Error:[/red] AKASHIC_LLM_API_KEY not set. "
            "Add it to your .env file or environment.",
        )
        raise typer.Exit(1)

    console.print()
    console.print("[bold]◈ Akashic[/bold] — Format specification")
    console.print(f"  Source: [dim]{spec_path}[/dim]")
    console.print()
    console.print("  ├─ [dim]formatting spec...[/dim]")

    intended_spec = asyncio.run(_run_format_spec(spec_text, config))

    spec_json = intended_spec.model_dump_json(indent=2)

    if output:
        out_path = Path(output).expanduser()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(spec_json)
        console.print(f"  └─ [dim]saved to {out_path}[/dim]")
    else:
        console.print("  └─ [dim]done[/dim]")
        console.print()
        console.print(spec_json)

    console.print()


async def _run_format_spec(spec_text: str, config: ScanConfig) -> "ImplicitSpec":
    """Run the spec formatter."""
    from akashic.spec.formatter import format_spec
    return await format_spec(
        spec_text=spec_text,
        api_key=config.llm_api_key,
        model=config.llm_model,
        base_url=config.llm_base_url,
    )


@app.command()
def login(
    url: str = typer.Argument(..., help="URL of the web app to log into"),
) -> None:
    """Log into a web app and save the session for future scans.

    Opens a browser window. Log in normally, then press ENTER in the terminal.
    The session (cookies, localStorage) is saved to ~/.akashic/auth/ so
    subsequent `akashic scan` commands for this domain authenticate automatically.
    """
    url = _validate_url(url)
    asyncio.run(_run_login(url))


async def _run_login(url: str) -> None:
    """Open a headed browser, let the user log in, save auth state."""
    from playwright.async_api import async_playwright
    from akashic.agent.auth import save_auth_state
    from akashic.config import auth_state_path_for_url

    dest = auth_state_path_for_url(url)

    console.print()
    console.print("[bold]◈ Akashic — Login[/bold]")
    console.print()
    console.print(f"  Opening [bold]{url}[/bold] in a browser.")
    console.print("  Log in normally, then come back here and press [bold]ENTER[/bold].")
    console.print()

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=False,
            args=[
                "--disable-infobars",
                "--disable-blink-features=AutomationControlled",
            ],
        )
        context = await browser.new_context(
            viewport={"width": 1280, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
        )
        page = await context.new_page()

        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=15000)
        except Exception:
            await page.goto(url, wait_until="commit", timeout=15000)

        # Wait for user to log in
        await asyncio.get_event_loop().run_in_executor(None, input)

        await save_auth_state(context, str(dest))
        await browser.close()

    console.print(f"  ✓ Session saved to [dim]{dest}[/dim]")
    console.print(f"  Future scans of this domain will use it automatically.")
    console.print()
