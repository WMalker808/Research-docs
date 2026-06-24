"""Card rendering.

Two stages:
  1. render_html(spec) builds the Guardian-styled card as a self-contained HTML
     string. The frontend previews this exact HTML in an iframe, so what you see
     is what you download.
  2. render_png(browser, html) screenshots the .card element at 1080x1080 using
     a shared Playwright Chromium instance.
"""

from __future__ import annotations

import html as html_lib
from pathlib import Path
from typing import TYPE_CHECKING

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.models import CardSpec, Layout

if TYPE_CHECKING:  # avoid importing Playwright on the pure-render path
    from playwright.async_api import Browser

_TEMPLATES = Path(__file__).resolve().parent.parent / "templates"
_env = Environment(
    loader=FileSystemLoader(str(_TEMPLATES)),
    autoescape=select_autoescape(["html", "j2"]),
)


def _headline_size(text: str) -> int:
    """Pick a headline font size that keeps long headlines from overflowing."""
    n = len(text)
    if n <= 40:
        return 104
    if n <= 60:
        return 90
    if n <= 80:
        return 76
    if n <= 110:
        return 64
    return 54


def _emphasise(headline: str, word: str | None) -> str:
    """HTML-escape the headline and wrap the first occurrence of ``word`` in an
    accent span. Returns markup safe to drop into the template unescaped."""
    escaped = html_lib.escape(headline)
    if not word:
        return escaped
    target = html_lib.escape(word)
    idx = escaped.find(target)
    if idx == -1:
        return escaped
    return (
        escaped[:idx]
        + f'<span class="accent">{target}</span>'
        + escaped[idx + len(target) :]
    )


def render_html(spec: CardSpec) -> str:
    layout = spec.design.layout
    # The 'quote' layout needs an actual quote; degrade gracefully if absent.
    if layout == Layout.quote and not spec.pull_quote:
        layout = Layout.standfirst

    headline_html = _emphasise(spec.copy.headline, spec.copy.emphasis_word)
    quote_html = html_lib.escape(spec.pull_quote) if spec.pull_quote else ""

    sizing_text = spec.pull_quote if layout == Layout.quote else spec.copy.headline

    template = _env.get_template("card.html.j2")
    return template.render(
        copy=spec.copy,
        design=spec.design,
        layout=layout.value,
        headline_html=headline_html,
        quote_html=quote_html,
        headline_size=_headline_size(sizing_text or spec.copy.headline),
    )


async def render_png(browser: "Browser", html: str) -> bytes:
    """Screenshot the card to a 1080x1080 PNG."""
    page = await browser.new_page(viewport={"width": 1080, "height": 1080})
    try:
        await page.set_content(html, wait_until="networkidle")
        # Give the web fonts a beat to paint.
        await page.wait_for_timeout(300)
        element = await page.query_selector(".card")
        if element is None:  # pragma: no cover - template guarantees .card
            raise RuntimeError("card element not found in rendered HTML")
        return await element.screenshot(type="png")
    finally:
        await page.close()
