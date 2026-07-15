# Guardian tools

Two tools that share one FastAPI app and one **CAPI (Guardian Content API)** key:

1. **Audience-usage dashboard** (`/dashboard`) — monitors adoption of the
   *intended-audience* signifier, the `tracking/audience/*` tag that marks
   whether a piece is aimed at a `global`, `uk`, `au`, … readership. See
   [Audience-usage dashboard](#audience-usage-dashboard) below.
2. **Guardian → Instagram card studio** (`/`) — the original multi-agent tool.

The dashboard needs **only** the CAPI key. The card studio additionally needs an
Anthropic key and Chromium; if those are absent the app still boots and the
dashboard works — the card endpoints just return `503`.

---

## Audience-usage dashboard

Paste-free: open `/dashboard` and it answers one question first —

> **What share of our content carries an audience tag, and what share has none set?**

It then breaks the tagged portion down by audience (`global` / `uk` / `au` / …),
trends adoption over time, shows which desks are using it, and lists the most
recent tagged pieces.

### How it identifies the feature

The signifier is a CAPI **tag** in the `tracking/audience/*` family (e.g.
`tracking/audience/global` → "Global"). The dashboard **auto-discovers the whole
family** from `GET /tags?type=tracking&q=audience` — it never hardcodes specific
audiences, so a new value (say `us`) appears automatically. It deliberately
ignores `tracking/commissioningdesk/*`, which is a *different* signifier (which
desk commissioned a piece, not its intended audience).

### How it measures usage

All from plain CAPI search — no body parsing:

| Metric | Query |
|---|---|
| Total content in window (denominator) | `GET /search?from-date=…` → `response.total` |
| Tagged content per audience (accurate) | `GET /search?tag=<id>&from-date=…` → `response.total` |
| Trend / sections / recent items | paged `GET /search?tag=<id>&order-by=newest` (sampled, capped) |

Coverage % and the per-audience counts use the exact `total` fields; only the
trend/section/recent views are sampled (and flagged when a tag is high-volume).

Code: `app/capi.py` (client + pure, unit-tested parsers/aggregation),
`static/dashboard.html` + `static/dashboard.js` (self-contained, theme-aware
charts). Tests: `tests/test_capi.py` (runs offline against real-shaped
fixtures in `tests/fixtures/`).

---

## Guardian → Instagram card studio

A genuine multi-agent web tool. Paste a Guardian article URL and three Claude
agents turn it into a square Instagram card styled in the Guardian's own house
design.

## How it works

```
theguardian.com URL
        │
        ▼
 Guardian Open Platform API   ── clean structured article (body, standfirst, pillar…)
        │
        ▼
 ┌──────────────────────── multi-agent pipeline ────────────────────────┐
 │  1. Extractor     reads the body → a compact brief (key points, quote) │
 │  2. Editor        writes kicker + headline + standfirst in-voice       │
 │  3. Art Director  picks the pillar palette, layout, and emphasis       │
 └───────────────────────────────────────────────────────────────────────┘
        │
        ▼
 Guardian-styled HTML card  ──►  preview in browser  +  1080×1080 PNG download
```

Each agent is a separate Claude call (`claude-opus-4-8`) with its own system
prompt and its own typed output schema (Pydantic structured outputs). The
orchestrator chains them, passing each agent's validated artifact to the next.
The agents' working is surfaced in the UI so you can see what each one decided.

### Why three agents?

The roles are genuinely separable concerns:

- **Extractor** — comprehension. Pulls faithful facts from the article body so
  the editor works from a tight brief, not 1,500 words.
- **Editor** — voice. Writes plain, precise, active copy the Guardian way, with
  no facts beyond the brief.
- **Art Director** — design. Maps the story to a Guardian pillar palette
  (News / Opinion / Sport / Culture / Lifestyle), chooses a layout, and picks a
  word to emphasise. Palettes are enforced in code so output is always on-brand.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                 # then set CAPI_KEY

# Card studio only (optional): PNG rendering needs a browser
playwright install chromium
```

You need:

- A free **CAPI key** (Guardian Content API) — required by both tools.
  https://open-platform.theguardian.com/access/
- *(Card studio only)* an **Anthropic API key** — https://console.anthropic.com/

## Run

```bash
uvicorn app.main:app --reload
```

- **Audience dashboard:** http://127.0.0.1:8000/dashboard — works with just the
  CAPI key.
- **Card studio:** http://127.0.0.1:8000/ — paste a Guardian article link, click
  **Generate card**, then **Download PNG** (needs the Anthropic key + Chromium).

## Project layout

```
app/
  main.py            FastAPI app + lifespan; card studio (Anthropic/Chromium) is optional
  capi.py            CAPI usage client + pure parsers — powers the audience dashboard
  guardian.py        Content API client (URL → structured article) — card studio
  models.py          Pydantic schemas — the contract between agents
  card.py            HTML render + Playwright screenshot
  agents/            the three card-studio agents (extractor, editor, art director, orchestrator)
static/
  dashboard.html     audience-usage dashboard (self-contained, theme-aware)
  dashboard.js       dashboard charts (SVG, no external libraries)
  index.html + app.js + styles.css   card studio UI
tests/
  test_capi.py       offline tests for the dashboard's parsing/aggregation
  fixtures/          real-shaped CAPI responses
```

## Notes on fidelity

- The Guardian's headline typeface (Guardian Headline / Egyptian) is
  proprietary and not redistributable. The card uses **Source Serif 4** as a
  close free substitute and **Source Sans 3** for labels.
- The pillar colours approximate the Guardian's "Source" design system. Tweak
  `PILLAR_PALETTE` in `app/agents/art_director.py` to taste.
- This is an unofficial tool and is not affiliated with or endorsed by the
  Guardian. Respect their content's copyright when sharing generated cards.
