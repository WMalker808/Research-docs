"""Guardian Content API (CAPI) client for commissioning-tag coverage.

The Guardian marks who commissioned a piece with a *commissioning tag*: an
optional, internal-tracking tag of ``type: "tracking"`` whose id lives under
``tracking/commissioningdesk/`` (for example
``tracking/commissioningdesk/uk-news``). These tags are not returned by the
API unless you ask for them, so every request here sets ``show-tags=tracking``.

Given a date window this module pages through the ``/search`` endpoint and
reports what share of Guardian content carries no commissioning tag.

Get a free developer key at https://open-platform.theguardian.com/access/ and
set ``GUARDIAN_API_KEY``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

import requests

CONTENT_BASE = "https://content.guardianapis.com"

# A commissioning tag is a tracking tag whose id sits under this path.
COMMISSIONING_PREFIX = "tracking/commissioningdesk/"

# CAPI caps page-size at 200; the developer tier allows ~50 req/sec and 500
# calls/day, so we cap how many pages we walk to stay well inside that.
MAX_PAGE_SIZE = 200
DEFAULT_MAX_PAGES = 40


class CapiError(RuntimeError):
    """Raised when CAPI cannot satisfy a request."""


@dataclass
class Coverage:
    """The coverage result for one query window."""

    total: int
    with_tag: int
    from_date: str
    to_date: str
    pages_read: int
    truncated: bool = False
    #: Sample content ids that are missing a commissioning tag (for spot-checks).
    missing_samples: list[str] = field(default_factory=list)

    @property
    def missing(self) -> int:
        return self.total - self.with_tag

    @property
    def missing_pct(self) -> float:
        """Percentage of content with no commissioning tag (0.0 if no content)."""
        if self.total == 0:
            return 0.0
        return round(self.missing / self.total * 100, 1)

    @property
    def with_pct(self) -> float:
        if self.total == 0:
            return 0.0
        return round(self.with_tag / self.total * 100, 1)


def has_commissioning_tag(item: dict) -> bool:
    """True if a CAPI content item carries at least one commissioning tag."""
    for tag in item.get("tags", []) or []:
        if tag.get("type") == "tracking" and str(tag.get("id", "")).startswith(
            COMMISSIONING_PREFIX
        ):
            return True
    return False


def _get(session: requests.Session, params: dict) -> dict:
    """Issue one CAPI /search call and return the ``response`` object."""
    try:
        resp = session.get(f"{CONTENT_BASE}/search", params=params, timeout=30)
    except requests.RequestException as exc:  # network/DNS/timeout
        raise CapiError(f"Could not reach the Guardian API: {exc}") from exc

    if resp.status_code == 401 or resp.status_code == 403:
        raise CapiError(
            "Guardian API rejected the request "
            f"({resp.status_code}). Check GUARDIAN_API_KEY."
        )
    if resp.status_code == 429:
        raise CapiError("Guardian API rate limit hit (429). Try a smaller window.")
    try:
        resp.raise_for_status()
    except requests.HTTPError as exc:
        raise CapiError(f"Guardian API error: {exc}") from exc

    payload = resp.json().get("response")
    if not payload or payload.get("status") != "ok":
        raise CapiError(f"Unexpected Guardian API response: {resp.text[:200]}")
    return payload


def fetch_coverage(
    api_key: str,
    *,
    from_date: str,
    to_date: str,
    page_size: int = MAX_PAGE_SIZE,
    max_pages: int = DEFAULT_MAX_PAGES,
    session: requests.Session | None = None,
) -> Coverage:
    """Page through Guardian content in a window and compute coverage.

    ``from_date``/``to_date`` are ISO ``YYYY-MM-DD`` strings (inclusive).
    Returns a :class:`Coverage`. If the window has more pages than
    ``max_pages``, the result is marked ``truncated`` (the percentage is still
    computed over everything actually read).
    """
    if not api_key:
        raise CapiError("No Guardian API key set. Set GUARDIAN_API_KEY.")

    page_size = max(1, min(page_size, MAX_PAGE_SIZE))
    own_session = session is None
    session = session or requests.Session()

    total = 0
    with_tag = 0
    missing_samples: list[str] = []
    pages_read = 0
    truncated = False

    try:
        page = 1
        while page <= max_pages:
            params = {
                "api-key": api_key,
                "from-date": from_date,
                "to-date": to_date,
                "order-by": "newest",
                "page-size": page_size,
                "page": page,
                "show-tags": "tracking",
                "show-fields": "none",
            }
            payload = _get(session, params)
            results = payload.get("results", []) or []
            pages_read += 1

            for item in results:
                total += 1
                if has_commissioning_tag(item):
                    with_tag += 1
                elif len(missing_samples) < 10:
                    missing_samples.append(item.get("id", ""))

            total_pages = int(payload.get("pages", 1) or 1)
            if page >= total_pages:
                break
            if page >= max_pages:
                truncated = total_pages > max_pages
                break
            page += 1
    finally:
        if own_session:
            session.close()

    return Coverage(
        total=total,
        with_tag=with_tag,
        from_date=from_date,
        to_date=to_date,
        pages_read=pages_read,
        truncated=truncated,
        missing_samples=missing_samples,
    )


def window_dates(days: int, today: date | None = None) -> tuple[str, str]:
    """Return (from_date, to_date) ISO strings for a rolling window of ``days``."""
    days = max(1, days)
    today = today or date.today()
    start = today - timedelta(days=days - 1)
    return start.isoformat(), today.isoformat()
