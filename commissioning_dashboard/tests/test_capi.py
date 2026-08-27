"""Tests for the commissioning-tag coverage logic (mocked CAPI)."""

from __future__ import annotations

import os
import sys
from datetime import date

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from capi import (  # noqa: E402
    CapiError,
    Coverage,
    has_commissioning_tag,
    is_puzzle,
    fetch_coverage,
    window_dates,
)


def _item(*, ident: str, commissioning: bool) -> dict:
    tags = [{"id": "world/world", "type": "keyword"}]
    if commissioning:
        tags.append(
            {"id": "tracking/commissioningdesk/uk-news", "type": "tracking"}
        )
    else:
        # A tracking tag that is NOT a commissioning desk must not count.
        tags.append({"id": "tracking/commissioning/other", "type": "tracking"})
    return {
        "id": ident,
        "webTitle": f"Headline {ident}",
        "webUrl": f"https://www.theguardian.com/{ident}",
        "sectionName": "World news",
        "webPublicationDate": "2026-08-27T09:00:00Z",
        "tags": tags,
    }


def test_has_commissioning_tag_true():
    assert has_commissioning_tag(_item(ident="a", commissioning=True)) is True


def test_has_commissioning_tag_false_for_non_commissioning_tracking():
    assert has_commissioning_tag(_item(ident="b", commissioning=False)) is False


def test_has_commissioning_tag_no_tags():
    assert has_commissioning_tag({"id": "c"}) is False


def test_is_puzzle_by_type():
    assert is_puzzle({"id": "crosswords/x", "type": "crossword"}) is True


def test_is_puzzle_by_section():
    assert is_puzzle({"id": "crosswords/x", "sectionId": "crosswords"}) is True


def test_is_puzzle_false_for_article():
    assert is_puzzle({"id": "world/x", "type": "article", "sectionId": "world"}) is False


def test_is_puzzle_sudoku_by_series_tag():
    # Sudoku lives under lifeandstyle, not the crosswords section — caught by tag.
    sudoku = {
        "id": "lifeandstyle/2026/aug/27/sudoku-6543-hard",
        "type": "article",
        "sectionId": "lifeandstyle",
        "tags": [{"id": "lifeandstyle/series/sudoku", "type": "series"}],
    }
    assert is_puzzle(sudoku) is True


def _puzzle(ident: str) -> dict:
    return {
        "id": ident,
        "type": "crossword",
        "sectionId": "crosswords",
        "sectionName": "Crosswords",
        "webTitle": f"Crossword {ident}",
        "webUrl": f"https://www.theguardian.com/{ident}",
        "webPublicationDate": "2026-08-27T06:00:00Z",
        "tags": [{"id": "type/crossword", "type": "type"}],
    }


class _FakeResp:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status_code = status
        self.text = str(payload)

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests

            raise requests.HTTPError(f"status {self.status_code}")


class _FakeSession:
    """Serves a fixed set of pages keyed by the requested ``page`` param."""

    def __init__(self, pages):
        self._pages = pages
        self.calls = 0

    def get(self, url, params=None, timeout=None):
        self.calls += 1
        page = params["page"]
        results = self._pages[page - 1]
        return _FakeResp(
            {
                "response": {
                    "status": "ok",
                    "pages": len(self._pages),
                    "page": page,
                    "results": results,
                }
            }
        )

    def close(self):
        pass


def test_fetch_coverage_counts_across_pages():
    page1 = [_item(ident=f"p1-{i}", commissioning=i % 2 == 0) for i in range(4)]
    page2 = [_item(ident=f"p2-{i}", commissioning=False) for i in range(2)]
    session = _FakeSession([page1, page2])

    cov = fetch_coverage(
        "key", from_date="2026-08-01", to_date="2026-08-07", session=session
    )

    assert cov.total == 6
    assert cov.with_tag == 2  # only p1-0 and p1-2
    assert cov.missing == 4
    assert cov.missing_pct == round(4 / 6 * 100, 1)
    assert cov.pages_read == 2
    assert cov.truncated is False
    assert session.calls == 2
    # Missing articles are captured with display fields, tagged ones excluded.
    assert len(cov.missing_articles) == 4
    assert cov.missing_capped is False
    first = cov.missing_articles[0]
    assert first["title"] == "Headline p1-1"
    assert first["url"] == "https://www.theguardian.com/p1-1"
    assert first["section"] == "World news"
    assert first["date"] == "2026-08-27"


def test_fetch_coverage_caps_missing_list():
    page = [_item(ident=f"m-{i}", commissioning=False) for i in range(5)]
    session = _FakeSession([page])

    cov = fetch_coverage(
        "key",
        from_date="2026-08-01",
        to_date="2026-08-07",
        max_missing=2,
        session=session,
    )

    assert cov.total == 5
    assert cov.missing == 5
    assert len(cov.missing_articles) == 2  # list capped
    assert cov.missing_capped is True
    assert cov.missing_pct == 100.0  # percentage still over everything


def test_fetch_coverage_truncates_when_over_max_pages():
    pages = [[_item(ident=f"{p}-{i}", commissioning=False) for i in range(2)] for p in range(5)]
    session = _FakeSession(pages)

    cov = fetch_coverage(
        "key",
        from_date="2026-08-01",
        to_date="2026-08-07",
        max_pages=2,
        session=session,
    )

    assert cov.pages_read == 2
    assert cov.total == 4
    assert cov.truncated is True


def _sudoku(ident: str) -> dict:
    return {
        "id": ident,
        "type": "article",
        "sectionId": "lifeandstyle",
        "sectionName": "Life and style",
        "webTitle": f"Sudoku {ident}",
        "webUrl": f"https://www.theguardian.com/{ident}",
        "webPublicationDate": "2026-08-27T05:00:00Z",
        "tags": [{"id": "lifeandstyle/series/sudoku", "type": "series"}],
    }


def test_fetch_coverage_excludes_puzzles_by_default():
    page = [
        _item(ident="a", commissioning=True),
        _item(ident="b", commissioning=False),
        _puzzle("crosswords/2026/aug/27/cryptic"),
        _sudoku("lifeandstyle/2026/aug/27/sudoku-6543"),
    ]
    session = _FakeSession([page])

    cov = fetch_coverage(
        "key", from_date="2026-08-01", to_date="2026-08-07", session=session
    )

    assert cov.total == 2  # both puzzles dropped from the denominator
    assert cov.puzzles_excluded == 2
    assert cov.exclude_puzzles is True
    # The puzzle must not appear in the missing list even though it has no tag.
    assert all("crossword" not in a["id"] for a in cov.missing_articles)


def test_fetch_coverage_includes_puzzles_when_asked():
    page = [
        _item(ident="a", commissioning=True),
        _puzzle("crosswords/2026/aug/27/cryptic"),
    ]
    session = _FakeSession([page])

    cov = fetch_coverage(
        "key",
        from_date="2026-08-01",
        to_date="2026-08-07",
        exclude_puzzles=False,
        session=session,
    )

    assert cov.total == 2
    assert cov.puzzles_excluded == 0
    assert cov.exclude_puzzles is False
    assert cov.missing == 1  # the puzzle counts as untagged now


def test_fetch_coverage_requires_key():
    with pytest.raises(CapiError):
        fetch_coverage("", from_date="2026-08-01", to_date="2026-08-07")


def test_coverage_zero_items_is_safe():
    cov = Coverage(total=0, with_tag=0, from_date="x", to_date="y", pages_read=0)
    assert cov.missing_pct == 0.0
    assert cov.with_pct == 0.0


def test_window_dates_inclusive():
    frm, to = window_dates(7, today=date(2026, 8, 27))
    assert to == "2026-08-27"
    assert frm == "2026-08-21"  # 7 days inclusive
