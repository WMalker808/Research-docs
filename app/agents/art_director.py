"""Agent 3 — the Art Director.

Decides how the card looks: which Guardian pillar palette to use, which layout
fits the story, and the exact colours. It works from both the brief and the
Editor's copy (e.g. it leans on the layout that suits the copy length, and only
uses the 'quote' layout when there's a real quote).

The canonical pillar palettes below approximate the Guardian's "Source" design
system. We pass them to the agent AND enforce them in code, so the rendered
colours are always on-brand even if the model improvises.
"""

from __future__ import annotations

from anthropic import AsyncAnthropic

from app.models import CardDesign, EditorialCopy, ExtractedArticle, Pillar

from .base import run_agent

# Approximation of the Guardian pillar palette (bg, text, accent).
PILLAR_PALETTE: dict[Pillar, dict[str, str]] = {
    Pillar.news: {"background": "#052962", "text_color": "#ffffff", "accent_color": "#ffe500"},
    Pillar.opinion: {"background": "#f3e9d7", "text_color": "#052962", "accent_color": "#e05e00"},
    Pillar.sport: {"background": "#0a5a8a", "text_color": "#ffffff", "accent_color": "#90dcff"},
    Pillar.culture: {"background": "#1d1d1b", "text_color": "#f6f6f6", "accent_color": "#c9a14a"},
    Pillar.lifestyle: {"background": "#bb3b80", "text_color": "#ffffff", "accent_color": "#ffe500"},
}

SYSTEM = """You are the Guardian's social design lead. You choose how a story's
Instagram card looks, following the Guardian's pillar design system.

Pillar palettes (background / text / accent):
- news      -> #052962 / #ffffff / #ffe500  (deep blue, yellow accent)
- opinion   -> #f3e9d7 / #052962 / #e05e00  (cream, blue text, orange accent)
- sport     -> #0a5a8a / #ffffff / #90dcff  (blue)
- culture   -> #1d1d1b / #f6f6f6 / #c9a14a  (near-black, gold accent)
- lifestyle -> #bb3b80 / #ffffff / #ffe500  (pink)

Decisions:
1. pillar: map the article's pillar to one of the five above.
2. layout:
   - "quote"      only if there is a strong pull quote AND the story is opinion
     or culture-led.
   - "standfirst" when the standfirst adds real context (the usual choice).
   - "headline"   when the headline is strong enough to stand alone.
3. background / text_color / accent_color: use the exact palette for the pillar.
4. rationale: one sentence.

Return only valid #hex colours."""


def _build_user(brief: ExtractedArticle, copy: EditorialCopy) -> str:
    return f"""ARTICLE PILLAR: {brief.pillar_name}
SECTION: {brief.section_name}
HAS PULL QUOTE: {"yes" if brief.pull_quote else "no"}

CARD COPY
kicker: {copy.kicker}
headline: {copy.headline}
standfirst: {copy.standfirst}
emphasis word: {copy.emphasis_word or "(none)"}

Choose the design."""


def _coerce_palette(design: CardDesign) -> CardDesign:
    """Force the colours back onto the canonical pillar palette."""
    palette = PILLAR_PALETTE[design.pillar]
    return design.model_copy(update=palette)


async def direct(
    client: AsyncAnthropic,
    brief: ExtractedArticle,
    copy: EditorialCopy,
) -> CardDesign:
    design = await run_agent(
        client,
        system=SYSTEM,
        user=_build_user(brief, copy),
        schema=CardDesign,
        max_tokens=768,
        thinking=True,
    )
    return _coerce_palette(design)
