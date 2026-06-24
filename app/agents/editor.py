"""Agent 2 — the Editor.

Takes the Extractor's brief and writes the actual words on the card in the
Guardian's house voice: plain, precise, active, never sensational. Output is
short — a kicker, headline, standfirst, and a credit line.
"""

from __future__ import annotations

from anthropic import AsyncAnthropic

from app.models import EditorialCopy, ExtractedArticle

from .base import run_agent

SYSTEM = """You are a Guardian social media editor writing copy for a square
Instagram card. You work from a researcher's brief, not the full article.

Write in the Guardian's voice:
- Plain, precise, declarative English. Active verbs. No hype, no clickbait,
  no "you won't believe", no emoji.
- The headline states what happened or what is argued. It can be sharp, but it
  must be accurate to the brief. Aim for under 90 characters; shorter is better.
- The kicker is a short topic label (two or three words, sentence case) that
  sits above the headline, e.g. "Climate crisis", "Premier League", "Film".
- The standfirst adds one piece of context the headline omits. Under 160 chars.
- emphasis_word: optionally pick ONE word or short phrase that appears VERBATIM
  in your headline, to be highlighted in colour. Choose the word that carries
  the story. If nothing benefits, return null.
- attribution: use the byline if there is one, otherwise "The Guardian".

Never introduce facts that are not in the brief."""


def _build_user(brief: ExtractedArticle) -> str:
    points = "\n".join(f"- {p}" for p in brief.key_points)
    quote = brief.pull_quote or "(none)"
    return f"""PILLAR: {brief.pillar_name}
SECTION: {brief.section_name}
BYLINE: {brief.byline or "(none)"}
ORIGINAL HEADLINE: {brief.source_headline}
STANDFIRST: {brief.standfirst}

KEY POINTS:
{points}

NOTABLE QUOTE: {quote}

Write the card copy."""


async def write_copy(client: AsyncAnthropic, brief: ExtractedArticle) -> EditorialCopy:
    return await run_agent(
        client,
        system=SYSTEM,
        user=_build_user(brief),
        schema=EditorialCopy,
        max_tokens=1024,
        thinking=True,
    )
