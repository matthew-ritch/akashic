"""Phase 1: Reconnaissance — build a site map from the live browser DOM.

Uses Playwright to extract links, headings, and interactive elements from
the fully-rendered page (works with SPAs that return empty shells to HTTP).
"""

from __future__ import annotations

import asyncio
from urllib.parse import urljoin, urlparse

from playwright.async_api import Page

from akashic.models import PageMeta, SiteMap


async def run_browser_recon(
    page: Page,
    root_url: str,
    *,
    max_pages: int = 20,
    max_depth: int = 1,
    verbose: bool = False,
) -> SiteMap:
    """BFS-crawl using Playwright's rendered DOM.

    Navigates the *page* to discovered same-domain URLs, extracts metadata
    from each, then returns the page to *root_url* when done.
    """
    parsed_root = urlparse(root_url)
    base_domain = parsed_root.hostname

    site_map = SiteMap(root_url=root_url)

    visited: set[str] = set()
    queue: list[tuple[str, int]] = [(root_url, 0)]

    while queue and len(visited) < max_pages:
        url, depth = queue.pop(0)
        normalized = _normalize_url(url)

        if normalized in visited:
            continue
        if urlparse(url).hostname != base_domain:
            continue

        visited.add(normalized)

        # Navigate (skip if already on this page)
        if _normalize_url(page.url) != normalized:
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=15_000)
                # Give JS a moment to render
                await asyncio.sleep(1)
            except Exception:
                continue

        page_meta = await _extract_page_meta(page, url)
        if page_meta is None:
            continue

        site_map.pages.append(page_meta)

        if depth < max_depth:
            for link in page_meta.links:
                abs_link = urljoin(url, link)
                if (
                    _normalize_url(abs_link) not in visited
                    and urlparse(abs_link).hostname == base_domain
                ):
                    queue.append((abs_link, depth + 1))

    # Return to starting page so the exploration agent picks up where recon left off
    try:
        await page.goto(root_url, wait_until="domcontentloaded", timeout=15_000)
    except Exception:
        pass

    return site_map


async def _extract_page_meta(page: Page, url: str) -> PageMeta | None:
    """Extract metadata from the currently loaded Playwright page."""
    try:
        title = await page.title()
    except Exception:
        title = None

    try:
        meta_description = await page.evaluate(
            """() => {
                const el = document.querySelector('meta[name="description"]');
                return el ? el.getAttribute('content') : null;
            }"""
        )
    except Exception:
        meta_description = None

    try:
        data = await page.evaluate(
            """() => {
                const baseHost = location.hostname;

                // Headings
                const headings = Array.from(
                    document.querySelectorAll('h1, h2, h3')
                ).map(el => el.innerText.trim()).filter(Boolean).slice(0, 50);

                // All same-domain links
                const links = [];
                const seen = new Set();
                for (const a of document.querySelectorAll('a[href]')) {
                    let href = a.getAttribute('href');
                    if (!href || href.startsWith('#') || href.startsWith('mailto:')
                        || href.startsWith('tel:') || href.startsWith('javascript:'))
                        continue;
                    // Resolve relative URLs
                    try {
                        const resolved = new URL(href, location.href);
                        if (resolved.hostname !== baseHost) continue;
                        href = resolved.pathname + resolved.search;
                    } catch { continue; }
                    if (!seen.has(href)) {
                        seen.add(href);
                        links.push(href);
                    }
                }

                // Nav / header links with labels
                const navLinks = [];
                for (const container of document.querySelectorAll('nav, header, [role="navigation"]')) {
                    for (const a of container.querySelectorAll('a[href]')) {
                        const text = a.innerText.trim();
                        if (text) navLinks.push(text);
                    }
                }

                // Buttons
                const buttonLabels = [];
                for (const btn of document.querySelectorAll('button, [role="button"]')) {
                    const text = btn.innerText.trim();
                    if (text && text.length < 100) buttonLabels.push(text);
                }
                for (const inp of document.querySelectorAll('input[type="submit"]')) {
                    const val = inp.value;
                    if (val) buttonLabels.push(val);
                }

                // Form fields
                const formFields = [];
                for (const inp of document.querySelectorAll('input, select, textarea')) {
                    const name = inp.name || inp.placeholder || inp.type;
                    if (name && name !== 'hidden' && name !== 'submit')
                        formFields.push(name);
                }

                // Image alt texts
                const imageAlts = Array.from(document.querySelectorAll('img[alt]'))
                    .map(img => img.alt).filter(Boolean).slice(0, 20);

                // Body text snippet
                let textSnippet = '';
                if (document.body) {
                    textSnippet = document.body.innerText.substring(0, 500);
                }

                return { headings, links, navLinks, buttonLabels, formFields, imageAlts, textSnippet };
            }"""
        )
    except Exception:
        return None

    return PageMeta(
        url=url,
        title=title,
        meta_description=meta_description,
        headings=data.get("headings", []),
        links=data.get("links", []),
        nav_links=data.get("navLinks", []),
        button_labels=data.get("buttonLabels", []),
        form_fields=data.get("formFields", []),
        image_alt_texts=data.get("imageAlts", []),
        text_snippet=data.get("textSnippet", ""),
    )


def _normalize_url(url: str) -> str:
    """Normalize URL for deduplication."""
    parsed = urlparse(url)
    path = parsed.path.rstrip("/") or "/"
    return f"{parsed.scheme}://{parsed.hostname}{path}"
