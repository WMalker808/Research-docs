# Commissioning tag coverage

A small Flask dashboard that answers one question:

> **What percentage of recent Guardian content has no commissioning tag?**

A *commissioning tag* is an optional, internal-tracking tag the Guardian uses
to record which desk commissioned a piece. In the Content API it appears as a
tag of `type: "tracking"` with an id under `tracking/commissioningdesk/`
(e.g. `tracking/commissioningdesk/uk-news`). These tags are only returned when
you ask for them, so every request sets `show-tags=tracking`.

The dashboard pages through the Content API `/search` endpoint for a rolling
window (default: last 7 days, whole Guardian) and shows the share of items
carrying no commissioning tag, the raw counts, and a list of the untagged
articles (title, section, date, and a link to each).

## How coverage is computed

```
theguardian.com content (CAPI /search, show-tags=tracking)
        │  page through the window, newest first
        ▼
for each item: does any tag have type=tracking and id starting
               "tracking/commissioningdesk/" ?
        │
        ▼
missing % = items without such a tag / total items in window
```

## Setup

```bash
cd commissioning_dashboard
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # then add your Guardian key
```

You need a free **Guardian Open Platform key**:
https://open-platform.theguardian.com/access/

## Run

```bash
flask --app app run           # or: python app.py
```

Open http://127.0.0.1:5000/. Change the window with the dropdown or `?days=N`
(1–90). Raw numbers are at `/api/coverage.json?days=N`.

**Puzzles** (crosswords, sudoku, etc.) legitimately have no commissioning tag,
so they're excluded from the data by default. Tick *Include puzzles* — or pass
`?puzzles=include` — to count them. The dashboard reports how many were
excluded. Puzzles are detected by CAPI content type (`crossword`), section
(`crosswords`), and puzzle series/keyword tags — so sudoku, which lives under
`lifeandstyle` rather than the crosswords section, is caught too. Extend
`PUZZLE_CONTENT_TYPES` / `PUZZLE_SECTION_IDS` / `PUZZLE_TAG_IDS` /
`PUZZLE_TAG_SUBSTRINGS` in `capi.py` to drop more puzzle formats.

## Notes

- **Scope** is the whole Guardian over the chosen window. Very large windows
  are sampled (newest first) up to `DEFAULT_MAX_PAGES` in `capi.py`; the UI
  flags when a result was sampled rather than exhaustive. Narrow the window
  for an exact figure, or raise the cap if your key's quota allows.
- The **untagged-article list** is capped at `DEFAULT_MAX_MISSING` (500) rows so
  a wide window doesn't render tens of thousands of entries; the headline
  percentage is still computed over every item read. The UI flags when the list
  was capped.
- Results are cached in-process for `COVERAGE_CACHE_TTL` seconds (default 15
  min) so a page refresh doesn't re-walk the API.
- This is an unofficial tool and is not affiliated with or endorsed by the
  Guardian.

## Tests

```bash
pip install pytest
pytest tests/
```

Tests mock CAPI responses, so no API key is needed to run them.
