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

# Puzzles (crosswords, sudoku, etc.) are editorial content that legitimately
# carries no commissioning tag, so they skew the coverage figure. We identify
# them three ways, because puzzle formats live in different places:
#   - crosswords are content type "crossword" in the "crosswords" section;
#   - sudoku (and other formats) live under other sections but carry a puzzle
#     series/keyword tag — e.g. sudoku is under lifeandstyle.
# The tag id substring check catches puzzle series wherever they're filed.
PUZZLE_CONTENT_TYPES = {"crossword"}
PUZZLE_SECTION_IDS = {"crosswords"}
PUZZLE_TAG_IDS = {
    "lifeandstyle/series/sudoku",
    "lifeandstyle/sudoku",
}
PUZZLE_TAG_SUBSTRINGS = ("sudoku", "crossword", "wordiply", "wordsearch")

# CAPI caps page-size at 200; the developer tier allows ~50 req/sec and 500
# calls/day, so we cap how many pages we walk to stay well inside that.
MAX_PAGE_SIZE = 200
DEFAULT_MAX_PAGES = 40

# How many missing articles to keep for the listing. The headline percentage is
# still computed over every item read; this only bounds the on-page list so a
# wide window doesn't render tens of thousands of rows.
DEFAULT_MAX_MISSING = 500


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
    #: Articles with no commissioning tag, capped at DEFAULT_MAX_MISSING. Each is
    #: a dict: id, title, url, section, date.
    missing_articles: list[dict] = field(default_factory=list)
    #: True if there are more missing articles than the list holds.
    missing_capped: bool = False
    #: Whether puzzles were dropped from the data, and how many were.
    exclude_puzzles: bool = True
    puzzles_excluded: int = 0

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


def is_puzzle(item: dict) -> bool:
    """True if a CAPI content item is a puzzle (crossword, sudoku, etc.).

    Requires series/keyword tags in the item (the client asks for them) so that
    puzzle formats filed outside the crosswords section are still caught.
    """
    if item.get("type") in PUZZLE_CONTENT_TYPES:
        return True
    if item.get("sectionId") in PUZZLE_SECTION_IDS:
        return True
    for tag in item.get("tags", []) or []:
        tag_id = str(tag.get("id", ""))
        if tag_id in PUZZLE_TAG_IDS:
            return True
        if any(word in tag_id for word in PUZZLE_TAG_SUBSTRINGS):
            return True
    return False


def _article_summary(item: dict) -> dict:
    """Pull the display fields for a missing article from a CAPI result."""
    return {
        "id": item.get("id", ""),
        "title": item.get("webTitle", "") or item.get("id", ""),
        "url": item.get("webUrl", ""),
        "section": item.get("sectionName", ""),
        "date": (item.get("webPublicationDate", "") or "")[:10],
    }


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
    max_missing: int = DEFAULT_MAX_MISSING,
    exclude_puzzles: bool = True,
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
    missing_articles: list[dict] = []
    missing_capped = False
    puzzles_excluded = 0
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
                # tracking → commissioning tags; series/keyword → puzzle detection.
                "show-tags": "tracking,series,keyword",
                "show-fields": "none",
            }
            payload = _get(session, params)
            results = payload.get("results", []) or []
            pages_read += 1

            for item in results:
                if exclude_puzzles and is_puzzle(item):
                    puzzles_excluded += 1
                    continue
                total += 1
                if has_commissioning_tag(item):
                    with_tag += 1
                elif len(missing_articles) < max_missing:
                    missing_articles.append(_article_summary(item))
                else:
                    missing_capped = True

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
        missing_articles=missing_articles,
        missing_capped=missing_capped,
        exclude_puzzles=exclude_puzzles,
        puzzles_excluded=puzzles_excluded,
    )


def window_dates(days: int, today: date | None = None) -> tuple[str, str]:
    """Return (from_date, to_date) ISO strings for a rolling window of ``days``."""
    days = max(1, days)
    today = today or date.today()
    start = today - timedelta(days=days - 1)
    return start.isoformat(), today.isoformat()
