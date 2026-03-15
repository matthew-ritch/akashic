"""Authentication handlers for the browser agent."""

from __future__ import annotations

from playwright.async_api import BrowserContext, Page

from akashic.config import AuthMethod, ScanConfig


def _log(msg: str) -> None:
    """Print an auth debug message."""
    from rich.console import Console
    Console(stderr=True).print(f"  │  [dim]auth: {msg}[/dim]")


async def handle_auth(page: Page, config: ScanConfig, on_prompt: object = None) -> None:
    """Handle authentication before exploration begins."""
    if config.auth_method == AuthMethod.NONE:
        _log("no auth configured")
        return

    _log(f"method={config.auth_method.value}")

    if config.auth_method == AuthMethod.MANUAL:
        await _auth_manual(page, config, on_prompt=on_prompt)
    elif config.auth_method == AuthMethod.STORAGE_STATE:
        # Storage state is loaded at browser context creation time (in explorer.py),
        # not here. Just log that we're using it.
        _log(f"using saved auth state: {config.auth_state_path}")


async def _auth_manual(page: Page, config: ScanConfig, on_prompt: object = None) -> None:
    """Wait for the user to log in manually in the headed browser."""
    import asyncio

    if on_prompt:
        on_prompt()
    else:
        _log("waiting for you to log in — the browser is open on your screen")
        _log("press ENTER in this terminal when you're logged in and ready")

    # Block until the user presses Enter (run the blocking input() in a thread
    # so we don't freeze the event loop — Playwright needs it for the browser).
    await asyncio.get_event_loop().run_in_executor(None, input)

    _log(f"resuming — current URL: {page.url}")


async def save_auth_state(context: BrowserContext, path: str) -> None:
    """Save browser auth state (cookies + localStorage) to a JSON file."""
    from pathlib import Path
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    await context.storage_state(path=str(out))
    _log(f"saved auth state → {out}")
