"""Authentication handlers for the browser agent."""

from __future__ import annotations

from playwright.async_api import BrowserContext, Page

from akashic.config import AuthMethod, ScanConfig


def _log(msg: str) -> None:
    """Print an auth debug message."""
    from rich.console import Console
    Console(stderr=True).print(f"  │  [dim]auth: {msg}[/dim]")


async def handle_auth(page: Page, context: BrowserContext, config: ScanConfig, on_prompt: object = None) -> None:
    """Handle authentication before exploration begins."""
    if config.auth_method == AuthMethod.NONE:
        _log("no auth configured")
        return

    _log(f"method={config.auth_method.value}")

    if config.auth_method == AuthMethod.COOKIE:
        await _auth_cookie(context, config)
    elif config.auth_method == AuthMethod.FORM:
        await _auth_form(page, config)
    elif config.auth_method == AuthMethod.LOCAL_STORAGE:
        await _auth_local_storage(page, config)
    elif config.auth_method == AuthMethod.MANUAL:
        await _auth_manual(page, config, on_prompt=on_prompt)


async def _auth_cookie(context: BrowserContext, config: ScanConfig) -> None:
    """Inject a session cookie into the browser context."""
    if not config.session_cookie_name or not config.session_cookie_value:
        return

    from urllib.parse import urlparse
    parsed = urlparse(config.target_url)
    hostname = parsed.hostname or ""

    # Use an explicit override if provided; otherwise derive the dot-prefixed
    # root domain so the cookie is valid across all subdomains (e.g. .loom.com
    # covers both www.loom.com and app.loom.com).
    if config.session_cookie_domain:
        domain = config.session_cookie_domain
    else:
        parts = hostname.split(".")
        # Keep only the last two labels (works for most TLDs; set
        # AKASHIC_SESSION_COOKIE_DOMAIN explicitly for e.g. .co.uk sites).
        root = ".".join(parts[-2:]) if len(parts) >= 2 else hostname
        domain = f".{root}"

    await context.add_cookies([
        {
            "name": config.session_cookie_name,
            "value": config.session_cookie_value,
            "domain": domain,
            "path": "/",
            "secure": True,
            "sameSite": "Lax",
        }
    ])
    _log(f"injected cookie {config.session_cookie_name}=...{config.session_cookie_value[-8:]} on domain={domain}")


async def _auth_local_storage(page: Page, config: ScanConfig) -> None:
    """Inject a JWT (or any token) into localStorage then reload.

    Many SPAs store their auth token in localStorage rather than a cookie.
    Set AKASHIC_AUTH_METHOD=local_storage together with
    AKASHIC_LOCAL_STORAGE_KEY and AKASHIC_LOCAL_STORAGE_VALUE in your .env.
    """
    if not config.local_storage_key or not config.local_storage_value:
        return

    # Navigate to the target origin so we are on the right domain before
    # touching localStorage (cross-origin access is blocked).
    try:
        await page.goto(config.target_url, wait_until="networkidle", timeout=15000)
    except Exception:
        await page.goto(config.target_url, wait_until="domcontentloaded", timeout=15000)

    await page.evaluate(
        "([key, val]) => localStorage.setItem(key, val)",
        [config.local_storage_key, config.local_storage_value],
    )

    # Reload so the app picks up the newly stored token.
    try:
        await page.reload(wait_until="networkidle", timeout=15000)
    except Exception:
        await page.reload(wait_until="domcontentloaded", timeout=15000)


async def _auth_form(page: Page, config: ScanConfig) -> None:
    """Auto-fill a standard login form."""
    if not config.username or not config.password:
        return

    login_url = config.login_url or config.target_url
    try:
        await page.goto(login_url, wait_until="networkidle", timeout=15000)
    except Exception:
        await page.goto(login_url, wait_until="domcontentloaded", timeout=15000)

    # Find email/username field
    username_filled = False
    for selector in [
        'input[type="email"]',
        'input[name*="email"]',
        'input[name*="username"]',
        'input[name*="user"]',
        'input[autocomplete="email"]',
        'input[autocomplete="username"]',
    ]:
        locator = page.locator(selector)
        if await locator.count() > 0:
            await locator.first.fill(config.username)
            username_filled = True
            break

    # Find password field
    password_filled = False
    password_locator = page.locator('input[type="password"]')
    if await password_locator.count() > 0:
        await password_locator.first.fill(config.password)
        password_filled = True

    if not username_filled or not password_filled:
        return

    # Submit
    for selector in [
        'button[type="submit"]',
        'input[type="submit"]',
        "button:has-text('Log in')",
        "button:has-text('Sign in')",
        "button:has-text('Login')",
        "button:has-text('Submit')",
    ]:
        locator = page.locator(selector)
        if await locator.count() > 0:
            await locator.first.click()
            break

    # Wait for navigation after login
    try:
        await page.wait_for_load_state("networkidle", timeout=10000)
    except Exception:
        pass

    # Basic verification — check if we're still on the login page
    current_url = page.url
    if login_url and current_url == login_url:
        # Might have failed — check for error messages
        body_text = await page.inner_text("body")
        error_indicators = ["invalid", "incorrect", "failed", "wrong password", "try again"]
        for indicator in error_indicators:
            if indicator in body_text.lower():
                raise RuntimeError(
                    f"Login appears to have failed — found '{indicator}' on page. "
                    "Check your credentials in .env."
                )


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
