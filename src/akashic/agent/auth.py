"""Authentication handlers for the browser agent."""

from __future__ import annotations

from playwright.async_api import BrowserContext, Page

from akashic.config import AuthMethod, ScanConfig


async def handle_auth(page: Page, context: BrowserContext, config: ScanConfig) -> None:
    """Handle authentication before exploration begins."""
    if config.auth_method == AuthMethod.NONE:
        return

    if config.auth_method == AuthMethod.COOKIE:
        await _auth_cookie(context, config)
    elif config.auth_method == AuthMethod.FORM:
        await _auth_form(page, config)


async def _auth_cookie(context: BrowserContext, config: ScanConfig) -> None:
    """Inject a session cookie into the browser context."""
    if not config.session_cookie_name or not config.session_cookie_value:
        return

    from urllib.parse import urlparse
    parsed = urlparse(config.target_url)
    domain = parsed.hostname

    await context.add_cookies([
        {
            "name": config.session_cookie_name,
            "value": config.session_cookie_value,
            "domain": domain,
            "path": "/",
        }
    ])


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
