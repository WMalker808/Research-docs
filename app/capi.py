"""Guardian Content API (CAPI) usage client — the 'intended audience' signifier.

The Guardian marks a piece's intended readership with a *tracking* tag in the
``tracking/audience/*`` family (e.g. ``tracking/audience/global`` -> "Global").
Because CAPI exposes it as an ordinary tag, we can measure adoption with plain
search queries — no body parsing, no heuristics, no guessing at slugs.

Two endpoints do all the work:

* ``GET /tags?type=tracking&q=audience`` — discover the audience tag *family*.
  We never hardcode "global" / "domestic": whatever audience values exist show
  up here, so the dashboard stays correct as the taxonomy grows.
* ``GET /search?tag=<id>&...`` — count and list the content carrying a tag.
  ``response.total`` gives adoption counts directly; the results give the
  per-section breakdown, the daily trend, and the recent-items list.

The parsing/aggregation helpers are pure functions of already-decoded JSON so
they can be unit-tested offline against real CAPI fixtures; the async functions
are a thin httpx layer over them.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

import httpx

CONTENT_BASE = "https://content.guardianapis.com"

# The tag family that carries the intended-audience signifier. Everything keys
# off this prefix — deliberately NOT off specific slugs like "global"/"domestic"
# so a new audience value is picked up automatically. Note this is distinct from
# ``tracking/commissioningdesk/*`` (which desk commissioned a piece); we ignore
# those.
AUDIENCE_TAG_PREFIX = "tracking/audience/"

# The signifier is edition-style, not a binary domestic/global split: values
# seen include global, uk, au (and, by the same pattern, us). CAPI's own titles
# are terse ("Au", "Uk"), so we prettify a known set for display and fall back
# to whatever CAPI returns for anything new — never guessing beyond this map.
AUDIENCE_LABELS = {
    "global": "Global",
    "uk": "UK",
    "us": "US",
    "au": "Australia",
    "international": "International",
}

# Safety cap on how many result pages we page through per tag per window, so a
# high-volume tag can't turn one dashboard load into hundreds of API calls.
_MAX_PAGES = 10
_PAGE_SIZE = 50


class CapiError(RuntimeError):
    """Raised when CAPI can't be reached or rejects the request."""


@dataclass(frozen=True)
class AudienceTag:
    """One value in the ``tracking/audience/*`` family."""

    id: str  # e.g. "tracking/audience/global"
    title: str  # e.g. "Global"

    @property
    def slug(self) -> str:
        """The bit after the prefix, e.g. "global"."""
        return self.id[len(AUDIENCE_TAG_PREFIX):] if self.id.startswith(
            AUDIENCE_TAG_PREFIX
        ) else self.id

    @property
    def label(self) -> str:
        """A display-friendly name: a known prettified label, else CAPI's title."""
        return AUDIENCE_LABELS.get(self.slug, self.title)


@dataclass
class ContentItem:
    """The subset of a CAPI search result the dashboard renders."""

    id: str
    title: str
    web_url: str
    published: datetime | None
    section: str
    pillar: str


@dataclass
class AudienceUsage:
    """Aggregated usage for a single audience value."""

    tag: AudienceTag
    total: int  # all-time count (unbounded by the window)
    window_count: int  # accurate count within the requested window
    by_day: dict[str, int]  # ISO date -> count, from the fetched sample
    by_section: dict[str, int]  # section name -> count, from the fetched sample
    recent: list[ContentItem] = field(default_factory=list)
    sample_capped: bool = False  # True if the trend/section sample hit the page cap


@dataclass
class Coverage:
    """How much of all content in the window carries *any* audience tag.

    ``tagged`` sums the accurate per-audience windowed totals. This assumes a
    piece carries at most one ``tracking/audience/*`` tag, which matches the
    editorial model (a piece is aimed at one audience); if that ever stops
    holding, ``tagged`` could slightly exceed reality where a piece is double
    tagged. ``coverage_pct`` is clamped so it can never read above 100%.
    """

    total_content: int  # all content published in the window
    tagged: int  # content carrying any audience tag (sum of windowed totals)

    @property
    def untagged(self) -> int:
        return max(self.total_content - self.tagged, 0)

    @property
    def coverage_pct(self) -> float:
        if not self.total_content:
            return 0.0
        return round(min(100.0, 100 * self.tagged / self.total_content), 1)

    @property
    def untagged_pct(self) -> float:
        return round(max(0.0, 100.0 - self.coverage_pct), 1)


# ---------------------------------------------------------------------------
# Pure parsers (unit-tested against fixtures — no network)
# ---------------------------------------------------------------------------
def parse_audience_tags(payload: dict) -> list[AudienceTag]:
    """Pull the ``tracking/audience/*`` tags out of a /tags response.

    Filters defensively: the ``q=audience`` search can also match, say, a
    commissioning-desk tag whose title mentions "audience", so we keep only ids
    that actually live under the audience prefix.
    """
    results = (payload.get("response") or {}).get("results") or []
    tags: list[AudienceTag] = []
    for t in results:
        tag_id = t.get("id", "")
        if tag_id.startswith(AUDIENCE_TAG_PREFIX):
            tags.append(AudienceTag(id=tag_id, title=t.get("webTitle") or tag_id))
    tags.sort(key=lambda x: x.title.lower())
    return tags


def _parse_published(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        # CAPI uses e.g. "2026-07-15T13:00:55Z".
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def parse_search_total(payload: dict) -> int:
    return int((payload.get("response") or {}).get("total") or 0)


def parse_search_results(payload: dict) -> list[ContentItem]:
    results = (payload.get("response") or {}).get("results") or []
    items: list[ContentItem] = []
    for r in results:
        items.append(
            ContentItem(
                id=r.get("id", ""),
                title=r.get("webTitle", ""),
                web_url=r.get("webUrl", ""),
                published=_parse_published(r.get("webPublicationDate")),
                section=r.get("sectionName", "") or "Unknown",
                pillar=r.get("pillarName", "") or "Unknown",
            )
        )
    return items


def aggregate(
    tag: AudienceTag,
    total: int,
    items: list[ContentItem],
    *,
    window_total: int | None = None,
    recent_limit: int = 10,
    sample_capped: bool = False,
) -> AudienceUsage:
    """Fold a tag's fetched results into the dashboard's usage shape.

    ``window_total`` is the *accurate* count in the window (from a page-size=1
    query); the trend and section breakdown come from the fetched ``items``
    sample, which may be capped. When ``window_total`` is omitted it defaults to
    the sample size (used in unit tests).
    """
    by_day: Counter[str] = Counter()
    by_section: Counter[str] = Counter()
    for it in items:
        if it.published is not None:
            by_day[it.published.date().isoformat()] += 1
        by_section[it.section] += 1

    recent = sorted(
        [it for it in items if it.published is not None],
        key=lambda x: x.published,  # type: ignore[arg-type,return-value]
        reverse=True,
    )[:recent_limit]

    return AudienceUsage(
        tag=tag,
        total=total,
        window_count=window_total if window_total is not None else len(items),
        by_day=dict(sorted(by_day.items())),
        by_section=dict(by_section.most_common()),
        recent=recent,
        sample_capped=sample_capped,
    )


def build_day_axis(days: int, end: date | None = None) -> list[str]:
    """A continuous list of ISO dates (oldest->newest), for gap-free trend lines."""
    end = end or datetime.now(timezone.utc).date()
    start = end - timedelta(days=days - 1)
    return [(start + timedelta(days=i)).isoformat() for i in range(days)]


def build_payload(
    coverage: Coverage,
    usages: list[AudienceUsage],
    *,
    window_days: int,
    end: date | None = None,
) -> dict:
    """Fold coverage + usages into the JSON the dashboard frontend consumes.

    Pure so the exact response contract is unit-tested. The headline is
    *coverage* — tagged vs untagged content; per-audience ``share_pct`` is the
    split *within* the tagged portion. Trend counts are aligned to a continuous
    day axis (zero-filled) so the frontend just plots.
    """
    end = end or datetime.now(timezone.utc).date()
    axis = build_day_axis(window_days, end=end)

    tagged = coverage.tagged
    audiences = []
    for u in usages:
        series = [u.by_day.get(day, 0) for day in axis]
        audiences.append(
            {
                "id": u.tag.id,
                "slug": u.tag.slug,
                "label": u.tag.label,
                "total": u.total,
                "window_count": u.window_count,
                "share_pct": round(100 * u.window_count / tagged, 1) if tagged else 0.0,
                "series": series,
                "sample_capped": u.sample_capped,
                "by_section": [
                    {"section": s, "count": c} for s, c in u.by_section.items()
                ],
                "recent": [
                    {
                        "title": it.title,
                        "url": it.web_url,
                        "published": it.published.isoformat()
                        if it.published
                        else None,
                        "section": it.section,
                        "pillar": it.pillar,
                    }
                    for it in u.recent
                ],
            }
        )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window_days": window_days,
        "day_axis": axis,
        "coverage": {
            "total_content": coverage.total_content,
            "tagged": coverage.tagged,
            "untagged": coverage.untagged,
            "coverage_pct": coverage.coverage_pct,
            "untagged_pct": coverage.untagged_pct,
        },
        "audiences": audiences,
        "totals": {
            "window_total": tagged,
            "all_time_total": sum(u.total for u in usages),
        },
    }


# ---------------------------------------------------------------------------
# Async I/O layer (thin wrapper over the parsers)
# ---------------------------------------------------------------------------
async def _get(client: httpx.AsyncClient, path: str, params: dict) -> dict:
    try:
        resp = await client.get(f"{CONTENT_BASE}{path}", params=params)
    except httpx.HTTPError as exc:  # network / DNS / timeout
        raise CapiError(f"Could not reach CAPI: {exc}") from exc
    if resp.status_code == 403:
        raise CapiError("CAPI rejected the request (403). Check the CAPI key.")
    if resp.status_code == 429:
        raise CapiError("CAPI rate limit hit (429). Try again shortly.")
    resp.raise_for_status()
    return resp.json()


async def discover_audience_tags(
    client: httpx.AsyncClient, api_key: str
) -> list[AudienceTag]:
    payload = await _get(
        client,
        "/tags",
        {"type": "tracking", "q": "audience", "page-size": 50, "api-key": api_key},
    )
    return parse_audience_tags(payload)


async def _fetch_window_items(
    client: httpx.AsyncClient,
    api_key: str,
    tag_id: str,
    from_date: str,
) -> tuple[list[ContentItem], bool]:
    """Page through a tag's content since ``from_date`` (up to the safety cap).

    Returns the items and whether the cap was hit (i.e. the sample is partial).
    """
    items: list[ContentItem] = []
    page = 1
    capped = False
    while page <= _MAX_PAGES:
        payload = await _get(
            client,
            "/search",
            {
                "tag": tag_id,
                "from-date": from_date,
                "order-by": "newest",
                "page-size": _PAGE_SIZE,
                "page": page,
                "show-fields": "none",
                "api-key": api_key,
            },
        )
        response = payload.get("response") or {}
        items.extend(parse_search_results(payload))
        total_pages = int(response.get("pages") or 1)
        if page >= total_pages:
            break
        if page >= _MAX_PAGES:
            capped = True
            break
        page += 1
    return items, capped


async def _fetch_total(
    client: httpx.AsyncClient,
    api_key: str,
    *,
    tag_id: str | None = None,
    from_date: str | None = None,
) -> int:
    """Read ``response.total`` for a query (page-size=1 is the cheapest count).

    With no ``tag_id`` this counts *all* content — the coverage denominator.
    """
    params: dict = {"page-size": 1, "api-key": api_key}
    if tag_id is not None:
        params["tag"] = tag_id
    if from_date is not None:
        params["from-date"] = from_date
    payload = await _get(client, "/search", params)
    return parse_search_total(payload)


async def collect_usage(
    client: httpx.AsyncClient,
    api_key: str,
    *,
    window_days: int = 90,
) -> tuple[Coverage, list[AudienceUsage]]:
    """Discover audience tags and measure coverage + per-audience usage.

    Returns the coverage summary (how much of all content is tagged) and the
    per-audience aggregates (all-time totals, accurate windowed counts, and a
    sampled trend/section/recent view).
    """
    tags = await discover_audience_tags(client, api_key)
    from_date = (
        datetime.now(timezone.utc).date() - timedelta(days=window_days - 1)
    ).isoformat()

    total_content = await _fetch_total(client, api_key, from_date=from_date)

    usages: list[AudienceUsage] = []
    for tag in tags:
        all_time = await _fetch_total(client, api_key, tag_id=tag.id)
        window_total = await _fetch_total(
            client, api_key, tag_id=tag.id, from_date=from_date
        )
        items, capped = await _fetch_window_items(client, api_key, tag.id, from_date)
        usages.append(
            aggregate(
                tag,
                all_time,
                items,
                window_total=window_total,
                sample_capped=capped,
            )
        )

    tagged = sum(u.window_count for u in usages)
    return Coverage(total_content=total_content, tagged=tagged), usages
