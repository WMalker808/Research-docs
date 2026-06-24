# Guardian → Instagram card studio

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
playwright install chromium          # one-time browser download for PNG rendering

cp .env.example .env                 # then add your two API keys
```

You need:

- An **Anthropic API key** — https://console.anthropic.com/
- A free **Guardian Open Platform key** — https://open-platform.theguardian.com/access/

## Run

```bash
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000, paste a Guardian article link, and click **Generate
card**. Use **Download PNG** to export at 1080×1080.

## Project layout

```
app/
  main.py            FastAPI app, lifespan (shared Anthropic + Chromium), routes
  guardian.py        Open Platform client (URL → structured article)
  models.py          Pydantic schemas — the contract between agents
  card.py            HTML render + Playwright screenshot
  agents/
    base.py          shared structured-output call helper
    extractor.py     agent 1
    editor.py        agent 2
    art_director.py  agent 3 (+ pillar palettes)
    orchestrator.py  chains the three agents
templates/card.html.j2   the Guardian-styled card
static/                  single-page UI (index.html, app.js, styles.css)
```

## Notes on fidelity

- The Guardian's headline typeface (Guardian Headline / Egyptian) is
  proprietary and not redistributable. The card uses **Source Serif 4** as a
  close free substitute and **Source Sans 3** for labels.
- The pillar colours approximate the Guardian's "Source" design system. Tweak
  `PILLAR_PALETTE` in `app/agents/art_director.py` to taste.
- This is an unofficial tool and is not affiliated with or endorsed by the
  Guardian. Respect their content's copyright when sharing generated cards.
