"""Browser control: instant URL opening + optional Playwright automation."""

from __future__ import annotations

import webbrowser
from typing import Any


def open_url(url: str) -> dict[str, Any]:
    if not url.startswith(("http://", "https://", "file://")):
        url = "https://" + url
    opened = webbrowser.open(url)
    return {"url": url, "opened": bool(opened)}


def playwright_fetch(url: str, wait_ms: int = 1000, headless: bool = True) -> dict[str, Any]:
    """Optional Playwright page fetch (requires requirements-browser.txt)."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        page = browser.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        if wait_ms > 0:
            page.wait_for_timeout(wait_ms)
        title = page.title()
        text = page.inner_text("body")[:20000]
        final_url = page.url
        browser.close()
    return {"url": final_url, "title": title, "text": text}
