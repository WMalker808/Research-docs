"""Shared data models.

These Pydantic models double as the structured-output schemas for the three
agents. Each agent emits exactly one of these, and the orchestrator passes the
artifact forward to the next agent. Keeping them here (rather than inline in
each agent) makes the contract between agents explicit.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Stage 1 — Extractor output
# ---------------------------------------------------------------------------
class ExtractedArticle(BaseModel):
    """Structured facts pulled out of the raw Guardian article body."""

    source_headline: str = Field(description="The article's original headline.")
    standfirst: str = Field(
        description="The article's standfirst / trail text, lightly cleaned.",
    )
    key_points: list[str] = Field(
        description="3-5 short factual points that capture what the article is about.",
    )
    pull_quote: str | None = Field(
        default=None,
        description="A single striking quote or sentence from the body, if one exists.",
    )
    byline: str | None = Field(default=None, description="Author name(s), if present.")
    section_name: str = Field(description="The Guardian section, e.g. 'World news'.")
    pillar_name: str = Field(
        description="The Guardian pillar: News, Opinion, Sport, Culture, or Lifestyle.",
    )


# ---------------------------------------------------------------------------
# Stage 2 — Editor output
# ---------------------------------------------------------------------------
class EditorialCopy(BaseModel):
    """The words that actually go on the card, written in the Guardian's voice."""

    kicker: str = Field(
        description="A short topic label shown above the headline, e.g. 'Climate crisis'. "
        "Two or three words, sentence case.",
    )
    headline: str = Field(
        description="A punchy, accurate headline for the card. Plain, active, no clickbait. "
        "Aim for under 90 characters.",
    )
    standfirst: str = Field(
        description="One or two sentences of supporting context, under 160 characters.",
    )
    emphasis_word: str | None = Field(
        default=None,
        description="A single word or short phrase taken verbatim from the headline to "
        "highlight in the accent colour. Must appear exactly in the headline, or be null.",
    )
    attribution: str = Field(
        description="Credit line for the foot of the card, e.g. the byline or 'The Guardian'.",
    )


# ---------------------------------------------------------------------------
# Stage 3 — Art Director output
# ---------------------------------------------------------------------------
class Pillar(str, Enum):
    news = "news"
    opinion = "opinion"
    sport = "sport"
    culture = "culture"
    lifestyle = "lifestyle"


class Layout(str, Enum):
    headline = "headline"  # headline only, large
    standfirst = "standfirst"  # headline + standfirst
    quote = "quote"  # lead with the pull quote


class CardDesign(BaseModel):
    """Design decisions: which pillar palette, layout, and emphasis to use."""

    pillar: Pillar = Field(description="Which Guardian pillar palette to use.")
    layout: Layout = Field(description="Which card layout best fits this story.")
    background: str = Field(description="Background colour as a #hex string.")
    text_color: str = Field(description="Primary text colour as a #hex string.")
    accent_color: str = Field(
        description="Accent colour (kicker, emphasis, rule) as a #hex string.",
    )
    rationale: str = Field(
        description="One sentence explaining the design choice.",
    )


# ---------------------------------------------------------------------------
# Final assembled card spec (returned to the frontend)
# ---------------------------------------------------------------------------
class CardSpec(BaseModel):
    copy: EditorialCopy
    design: CardDesign
    source_url: str
    pull_quote: str | None = None  # used only by the 'quote' layout
