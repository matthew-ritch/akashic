"""Phase 1: HTTP reconnaissance — build a site map without a browser."""

from __future__ import annotations

from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from akashic.models import PageMeta, SiteMap


async def run_recon(
    root_url: str,
    *,
    max_pages: int = 30,
    max_depth: int = 2,
    timeout: float = 10.0,
    verbose: bool = False,
    cookies: list[dict] | None = None,
) -> SiteMap:
    """Crawl a site via HTTP and return structured metadata.

    If *cookies* are provided (e.g. from a Playwright browser context),
    they are forwarded to the HTTP client so that the crawl sees the
    authenticated app rather than the marketing/login page.
    """
    parsed_root = urlparse(root_url)
    base_domain = parsed_root.hostname

    site_map = SiteMap(root_url=root_url)

    # Build httpx cookie jar from browser cookies when available
    jar = httpx.Cookies()
    for c in cookies or []:
        jar.set(c["name"], c["value"], domain=c.get("domain", ""))

    # Try robots.txt and sitemap.xml
    async with httpx.AsyncClient(
        follow_redirects=True,
        timeout=timeout,
        cookies=jar,
        headers={"User-Agent": "Akashic/0.1 (product alignment scanner)"},
    ) as client:
        site_map.robots_txt = await _fetch_text(client, urljoin(root_url, "/robots.txt"))
        site_map.sitemap_xml = await _fetch_text(client, urljoin(root_url, "/sitemap.xml"))

        # BFS crawl
        visited: set[str] = set()
        queue: list[tuple[str, int]] = [(root_url, 0)]

        # Seed with sitemap URLs if available
        if site_map.sitemap_xml:
            for url in _extract_sitemap_urls(site_map.sitemap_xml, base_domain):
                if url not in visited:
                    queue.append((url, 1))

        while queue and len(visited) < max_pages:
            url, depth = queue.pop(0)
            normalized = _normalize_url(url)

            if normalized in visited:
                continue
            if urlparse(url).hostname != base_domain:
                continue

            visited.add(normalized)

            page = await _fetch_page(client, url)
            if page is None:
                continue

            site_map.pages.append(page)

            # Queue discovered links
            if depth < max_depth:
                for link in page.links:
                    abs_link = urljoin(url, link)
                    if (
                        _normalize_url(abs_link) not in visited
                        and urlparse(abs_link).hostname == base_domain
                    ):
                        queue.append((abs_link, depth + 1))

    return site_map


async def _fetch_text(client: httpx.AsyncClient, url: str) -> str | None:
    """Fetch a URL and return text content, or None on failure."""
    try:
        resp = await client.get(url)
        if resp.status_code == 200:
            return resp.text
    except httpx.HTTPError:
        pass
    return None


async def _fetch_page(client: httpx.AsyncClient, url: str) -> PageMeta | None:
    """Fetch a page and extract metadata."""
    try:
        resp = await client.get(url)
        if resp.status_code != 200:
            return None
    except httpx.HTTPError:
        return None

    content_type = resp.headers.get("content-type", "")
    if "text/html" not in content_type:
        return None

    soup = BeautifulSoup(resp.text, "lxml")

    title_tag = soup.find("title")
    title = title_tag.get_text(strip=True) if title_tag else None

    meta_desc_tag = soup.find("meta", attrs={"name": "description"})
    meta_description = meta_desc_tag.get("content", "") if meta_desc_tag else None

    headings = [
        h.get_text(strip=True)
        for h in soup.find_all(["h1", "h2", "h3"])
    ]

    # All internal links
    links = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        links.append(href)

    # Nav / header links specifically
    nav_links = []
    for nav in soup.find_all(["nav", "header"]):
        for a in nav.find_all("a", href=True):
            nav_links.append(a.get_text(strip=True))

    # Buttons
    button_labels = [
        btn.get_text(strip=True)
        for btn in soup.find_all(["button"])
        if btn.get_text(strip=True)
    ]
    # Also input type=submit
    for inp in soup.find_all("input", attrs={"type": "submit"}):
        val = inp.get("value", "")
        if val:
            button_labels.append(val)

    # Form fields
    form_fields = []
    for form in soup.find_all("form"):
        for inp in form.find_all(["input", "select", "textarea"]):
            name = inp.get("name") or inp.get("placeholder") or inp.get("type", "")
            if name and name not in ("hidden", "submit"):
                form_fields.append(name)

    # Image alt text
    image_alt_texts = [
        img.get("alt", "")
        for img in soup.find_all("img")
        if img.get("alt")
    ]

    # Body text snippet
    body = soup.find("body")
    text_snippet = ""
    if body:
        text = body.get_text(separator=" ", strip=True)
        text_snippet = text[:500]

    return PageMeta(
        url=url,
        title=title,
        meta_description=meta_description,
        headings=headings,
        links=links,
        nav_links=nav_links,
        button_labels=button_labels,
        form_fields=form_fields,
        image_alt_texts=image_alt_texts,
        text_snippet=text_snippet,
    )


def _normalize_url(url: str) -> str:
    """Normalize URL for deduplication."""
    parsed = urlparse(url)
    # Strip fragment, trailing slash
    path = parsed.path.rstrip("/") or "/"
    return f"{parsed.scheme}://{parsed.hostname}{path}"


def _extract_sitemap_urls(sitemap_xml: str, base_domain: str | None) -> list[str]:
    """Extract URLs from a sitemap.xml."""
    soup = BeautifulSoup(sitemap_xml, "lxml-xml")
    urls = []
    for loc in soup.find_all("loc"):
        url = loc.get_text(strip=True)
        if base_domain is None or urlparse(url).hostname == base_domain:
            urls.append(url)
    return urls
