"""Guardian Open Platform client.

The Open Platform exposes every piece of Guardian content at a stable path that
mirrors the public URL. Given a theguardian.com URL we can fetch the same item
with clean structured fields (body text, standfirst, byline, pillar, section)
instead of scraping HTML.

Get a free developer key at https://open-platform.theguardian.com/access/ and
set GUARDIAN_API_KEY.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

CONTENT_BASE = "https://content.guardianapis.com"

# Tags that the Open Platform uses to mark the body/HTML — we strip them for the
# plain-text body the extractor reads.
_TAG_RE = re.compile(r"<[^>]+>")


class GuardianError(RuntimeError):
    """Raised when a URL can't be resolved to Guardian content."""


@dataclass
class GuardianArticle:
    """The subset of Open Platform fields the pipeline cares about."""

    url: str
    title: str
    standfirst: str
    trail_text: str
    body_text: str
    byline: str | None
    section_name: str
    pillar_name: str
    tags: list[str]


def _content_id_from_url(url: str) -> str:
    """Convert a theguardian.com URL into an Open Platform content id (its path)."""
    parsed = urlparse(url if "//" in url else f"https://{url}")
    host = parsed.netloc.lower()
    if "theguardian.com" not in host:
        raise GuardianError(
            f"Not a Guardian URL: {url!r}. Expected a theguardian.com link.",
        )
    path = parsed.path.strip("/")
    if not path:
        raise GuardianError(f"URL has no article path: {url!r}")
    return path


def _strip_html(html: str) -> str:
    text = _TAG_RE.sub("", html or "")
    return re.sub(r"\s+", " ", text).strip()


async def fetch_article(url: str, api_key: str) -> GuardianArticle:
    """Fetch a single Guardian article by its public URL."""
    content_id = _content_id_from_url(url)
    params = {
        "api-key": api_key,
        "show-fields": "headline,standfirst,trailText,byline,bodyText,body",
        "show-tags": "keyword",
        "format": "json",
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(f"{CONTENT_BASE}/{content_id}", params=params)

    if resp.status_code == 404:
        raise GuardianError(
            f"Guardian API could not find content for {url!r}. "
            "Double-check the link points at a single article.",
        )
    if resp.status_code == 403:
        raise GuardianError(
            "Guardian API rejected the request (403). Check GUARDIAN_API_KEY.",
        )
    resp.raise_for_status()

    payload = resp.json().get("response", {})
    content = payload.get("content")
    if not content:
        raise GuardianError(f"No article content returned for {url!r}.")

    fields = content.get("fields", {}) or {}
    body_text = fields.get("bodyText") or _strip_html(fields.get("body", ""))
    tags = [t.get("webTitle", "") for t in content.get("tags", []) if t.get("webTitle")]

    return GuardianArticle(
        url=content.get("webUrl", url),
        title=fields.get("headline") or content.get("webTitle", ""),
        standfirst=_strip_html(fields.get("standfirst", "")),
        trail_text=_strip_html(fields.get("trailText", "")),
        body_text=body_text,
        byline=fields.get("byline"),
        section_name=content.get("sectionName", ""),
        pillar_name=content.get("pillarName", "News"),
        tags=tags[:8],
    )
