"""Agent 1 — the Extractor.

Reads the raw article body and distils it into structured facts. It does NOT
write anything that goes on the card; its job is comprehension, so the Editor
downstream works from a clean, compact brief instead of the full article.
"""

from __future__ import annotations

from anthropic import AsyncAnthropic

from app.guardian import GuardianArticle
from app.models import ExtractedArticle

from .base import run_agent

SYSTEM = """You are a meticulous news desk researcher at the Guardian.
You are given the raw text of a single Guardian article. Your only job is to
read it carefully and pull out the facts another editor will need.

Rules:
- Be faithful to the article. Never invent facts, numbers, names, or quotes.
- key_points: 3-5 short, self-contained statements of what the article reports.
- pull_quote: copy ONE verbatim sentence or quotation from the body that is
  striking or central. If nothing stands out, return null.
- Keep the standfirst close to the article's own; just tidy obvious cruft.
- Preserve the section and pillar exactly as given."""


def _build_user(article: GuardianArticle) -> str:
    body = article.body_text[:8000]  # plenty for comprehension; keeps tokens sane
    return f"""SECTION: {article.section_name}
PILLAR: {article.pillar_name}
BYLINE: {article.byline or "(none)"}
ORIGINAL HEADLINE: {article.title}
STANDFIRST: {article.standfirst or article.trail_text}

ARTICLE BODY:
{body}"""


async def extract(client: AsyncAnthropic, article: GuardianArticle) -> ExtractedArticle:
    return await run_agent(
        client,
        system=SYSTEM,
        user=_build_user(article),
        schema=ExtractedArticle,
        max_tokens=1536,
    )
