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
    url: str = typer.Argument(..., help="URL of the web app to scan"),
    persona: str = typer.Option(
        "target",
        "--persona", "-p",
        help='Persona: "target", "power", "noob", or a custom description',
    ),
    output: Optional[str] = typer.Option(
        None, "--output", "-o",
        help="Override output directory (default: /data/scans)",
    ),
    port: int = typer.Option(4040, "--port", help="Report server port"),
    no_report: bool = typer.Option(False, "--no-report", help="Skip starting the report server"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show detailed progress"),
) -> None:
    """Scan a web app and generate its implicit spec."""
    url = _validate_url(url)
    config = ScanConfig.from_env_and_args(
        target_url=url,
        persona=persona,
        output_dir=output,
        report_port=port,
        verbose=verbose,
    )

    if not config.llm_api_key:
        console.print(
            "[red]Error:[/red] AKASHIC_LLM_API_KEY not set. "
            "Add it to your .env file or environment.",
        )
        raise typer.Exit(1)

    # Create scan output directory
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%S")
    hostname = _sanitize_hostname(url)
    persona_slug = config.persona.lower().replace(" ", "-")[:20]
    scan_dir = Path(config.output_dir) / f"{timestamp}_{hostname}_{persona_slug}"
    scan_dir.mkdir(parents=True, exist_ok=True)
    (scan_dir / "screenshots").mkdir(exist_ok=True)

    console.print()
    console.print("[bold]◈ Akashic v0[/bold] — Implicit Spec Generator")
    console.print()
    console.print(f"  Scanning [bold]{url}[/bold] ...")

    start = time.time()
    result = asyncio.run(_run_scan(config, scan_dir))
    elapsed = time.time() - start

    console.print(f"  [dim]Done in {elapsed:.0f}s[/dim]")
    console.print()

    # Print the CLI spec output
    from akashic.report.renderer import render_cli_output
    render_cli_output(result, console)

    if not no_report:
        console.print()
        console.print(f"  Full report → [link=http://localhost:{port}/report]http://localhost:{port}/report[/link]")
        console.print(f"  Rerun with different persona → [dim]akashic scan {url} --persona \"noob\"[/dim]")
        console.print()

        from akashic.report.server import serve_report
        serve_report(scan_dir, port)


async def _run_scan(config: ScanConfig, scan_dir: Path) -> dict:
    """Run the full scan pipeline: recon → explore → synthesize."""
    from akashic.scanner.recon import run_recon
    from akashic.agent.explorer import run_exploration
    from akashic.spec.synthesizer import synthesize_spec
    from akashic.models import ScanMeta

    # Phase 1: curl reconnaissance
    console.print("  ├─ [dim]recon: fetching page structure[/dim]")
    site_map = await run_recon(config.target_url, verbose=config.verbose)

    route_count = len(site_map.pages)
    console.print(f"  ├─ [dim]recon: {route_count} routes found[/dim]")

    # Save site map
    (scan_dir / "site_map.json").write_text(site_map.model_dump_json(indent=2))

    # Phase 2: agentic browser exploration
    console.print("  ├─ [dim]agent: launching browser exploration[/dim]")
    exploration_log, exploration_transcript = await run_exploration(
        config=config,
        site_map=site_map,
        screenshots_dir=scan_dir / "screenshots",
    )

    console.print(
        f"  ├─ [dim]agent: {exploration_log.total_steps} actions, "
        f"{exploration_log.screenshots_taken} screenshots[/dim]"
    )

    # Save exploration log
    (scan_dir / "exploration_log.json").write_text(
        exploration_log.model_dump_json(indent=2)
    )

    # Phase 3: spec synthesis
    console.print("  ├─ [dim]synthesis: generating implicit spec[/dim]")
    implicit_spec = await synthesize_spec(
        config=config,
        site_map=site_map,
        exploration_transcript=exploration_transcript,
        screenshots_dir=scan_dir / "screenshots",
    )

    # Save spec
    (scan_dir / "implicit_spec.json").write_text(
        implicit_spec.model_dump_json(indent=2)
    )

    # Save metadata
    meta = ScanMeta(
        timestamp=scan_dir.name.split("_")[0],
        target_url=config.target_url,
        persona=config.persona,
        persona_description=config.persona_description,
        model=config.llm_model,
        total_steps=exploration_log.total_steps,
        screenshots_taken=exploration_log.screenshots_taken,
        scan_dir=str(scan_dir),
    )
    (scan_dir / "scan_meta.json").write_text(meta.model_dump_json(indent=2))

    # Render HTML report
    from akashic.report.renderer import render_html_report
    html = render_html_report(implicit_spec, meta)
    (scan_dir / "report.html").write_text(html)

    console.print(f"  └─ [dim]done · {route_count} pages · {exploration_log.total_steps} actions[/dim]")

    return {
        "spec": implicit_spec,
        "meta": meta,
        "site_map": site_map,
        "exploration_log": exploration_log,
    }


@app.command()
def list_scans(
    output: str = typer.Option("/data/scans", "--output", "-o", help="Scans directory"),
) -> None:
    """List previous scan results."""
    scans_dir = Path(output)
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
    output: str = typer.Option("/data/scans", "--output", "-o", help="Scans directory"),
    port: int = typer.Option(4040, "--port", help="Report server port"),
) -> None:
    """Serve the HTML report for a previous scan."""
    scans_dir = Path(output)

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

    console.print(f"  Serving report from [bold]{scan_dir.name}[/bold]")

    from akashic.report.server import serve_report
    serve_report(scan_dir, port)
