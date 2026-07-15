import json
from datetime import date, datetime, timezone
from pathlib import Path

from app.capi import (
    AUDIENCE_TAG_PREFIX,
    AudienceTag,
    Coverage,
    aggregate,
    build_day_axis,
    build_payload,
    parse_audience_tags,
    parse_search_results,
    parse_search_total,
)

_FIXTURES = Path(__file__).parent / "fixtures"


def _load(name: str) -> dict:
    return json.loads((_FIXTURES / name).read_text())


# --- tag discovery ----------------------------------------------------------
def test_parse_audience_tags_keeps_only_the_family():
    tags = parse_audience_tags(_load("capi_tags_audience.json"))
    ids = [t.id for t in tags]
    # The confirmed real values are present...
    assert "tracking/audience/global" in ids
    assert "tracking/audience/au" in ids
    # ...and every returned tag lives under the audience prefix (the
    # "tracking/teams/audience-team" decoy is filtered out).
    assert all(i.startswith(AUDIENCE_TAG_PREFIX) for i in ids)
    assert "tracking/teams/audience-team" not in ids


def test_parse_audience_tags_sorted_by_title():
    tags = parse_audience_tags(_load("capi_tags_audience.json"))
    assert [t.title for t in tags] == sorted(t.title for t in tags)


def test_audience_tag_slug():
    assert AudienceTag("tracking/audience/global", "Global").slug == "global"


def test_audience_tag_label_prettifies_known_and_falls_back():
    # CAPI's terse title "Au" becomes a clean label...
    assert AudienceTag("tracking/audience/au", "Au").label == "Australia"
    # ...while an unknown value keeps whatever CAPI called it.
    assert AudienceTag("tracking/audience/mars", "Mars").label == "Mars"


def test_parse_audience_tags_empty_response():
    assert parse_audience_tags({"response": {"results": []}}) == []
    assert parse_audience_tags({}) == []


# --- search parsing ---------------------------------------------------------
def test_parse_search_total():
    assert parse_search_total(_load("capi_search_global.json")) == 42
    assert parse_search_total({}) == 0


def test_parse_search_results_fields():
    items = parse_search_results(_load("capi_search_global.json"))
    assert len(items) == 3
    first = items[0]
    assert first.section == "World news"
    assert first.pillar == "News"
    assert first.published == datetime(2026, 7, 15, 13, 0, 55, tzinfo=timezone.utc)
    assert first.web_url.startswith("https://www.theguardian.com/")


def test_parse_search_results_handles_missing_date():
    payload = {"response": {"results": [{"id": "x", "webTitle": "t"}]}}
    item = parse_search_results(payload)[0]
    assert item.published is None
    assert item.section == "Unknown"


# --- aggregation ------------------------------------------------------------
def test_aggregate_counts_by_day_and_section():
    tag = AudienceTag("tracking/audience/global", "Global")
    items = parse_search_results(_load("capi_search_global.json"))
    usage = aggregate(tag, total=42, items=items)

    assert usage.total == 42
    assert usage.window_count == 3
    # two pieces on the 15th, one on the 14th
    assert usage.by_day == {"2026-07-14": 1, "2026-07-15": 2}
    # World news (2) ranks above Environment (1)
    assert list(usage.by_section.items())[0] == ("World news", 2)
    assert usage.by_section["Environment"] == 1


def test_aggregate_recent_is_newest_first_and_limited():
    tag = AudienceTag("tracking/audience/global", "Global")
    items = parse_search_results(_load("capi_search_global.json"))
    usage = aggregate(tag, total=42, items=items, recent_limit=2)
    assert len(usage.recent) == 2
    assert usage.recent[0].published >= usage.recent[1].published


# --- day axis helper --------------------------------------------------------
def test_build_day_axis_is_continuous_and_ordered():
    axis = build_day_axis(7, end=date(2026, 7, 15))
    assert axis[0] == "2026-07-09"
    assert axis[-1] == "2026-07-15"
    assert len(axis) == 7


# --- coverage ---------------------------------------------------------------
def test_coverage_math():
    cov = Coverage(total_content=1000, tagged=250)
    assert cov.untagged == 750
    assert cov.coverage_pct == 25.0
    assert cov.untagged_pct == 75.0


def test_coverage_handles_zero_content():
    cov = Coverage(total_content=0, tagged=0)
    assert cov.coverage_pct == 0.0
    assert cov.untagged_pct == 100.0


def test_coverage_never_exceeds_100_if_double_tagged():
    # Defensive: summed tagged could exceed total if a piece is double tagged.
    cov = Coverage(total_content=100, tagged=120)
    assert cov.coverage_pct == 100.0
    assert cov.untagged == 0


# --- full payload -----------------------------------------------------------
def test_build_payload_shape_and_shares():
    items = parse_search_results(_load("capi_search_global.json"))
    # accurate windowed totals (would come from page-size=1 queries live)
    g = aggregate(
        AudienceTag("tracking/audience/global", "Global"), 42, items, window_total=3
    )
    au = aggregate(
        AudienceTag("tracking/audience/au", "Au"), 8, items[:1], window_total=1
    )
    coverage = Coverage(total_content=40, tagged=4)  # 4 of 40 pieces tagged

    payload = build_payload(coverage, [g, au], window_days=7, end=date(2026, 7, 15))

    assert payload["window_days"] == 7
    assert len(payload["day_axis"]) == 7
    assert payload["totals"]["all_time_total"] == 50  # 42 + 8

    # headline coverage: 4 tagged of 40 -> 10% covered, 90% not set
    assert payload["coverage"]["coverage_pct"] == 10.0
    assert payload["coverage"]["untagged"] == 36
    assert payload["coverage"]["untagged_pct"] == 90.0

    audiences = {a["slug"]: a for a in payload["audiences"]}
    # series is zero-filled and aligned to the 7-day axis
    assert audiences["global"]["series"] == [0, 0, 0, 0, 0, 1, 2]
    assert len(audiences["global"]["series"]) == 7
    # "Au" gets the prettified label
    assert audiences["au"]["label"] == "Australia"
    # per-audience share is the split WITHIN the tagged portion (3 + 1 = 4)
    assert audiences["global"]["share_pct"] == 75.0
    assert audiences["au"]["share_pct"] == 25.0
    # recent items carry through with links
    assert audiences["global"]["recent"][0]["url"].startswith("https://")
