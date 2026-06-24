"""The orchestrator.

This is the multi-agent pipeline: it runs the three specialist agents in
sequence, each consuming the previous one's structured output. Keeping the
chain in one place makes the data flow obvious:

    GuardianArticle
        --> Extractor  --> ExtractedArticle (a brief)
        --> Editor     --> EditorialCopy    (the words)
        --> ArtDirector--> CardDesign       (the look)
        --> CardSpec
"""

from __future__ import annotations

from dataclasses import dataclass

from anthropic import AsyncAnthropic

from app.guardian import GuardianArticle
from app.models import CardDesign, CardSpec, EditorialCopy, ExtractedArticle

from . import art_director, editor, extractor


@dataclass
class PipelineResult:
    """Everything the pipeline produced — the final spec plus the intermediate
    artifacts, so the UI can show its working."""

    spec: CardSpec
    brief: ExtractedArticle
    copy: EditorialCopy
    design: CardDesign


async def run_pipeline(
    client: AsyncAnthropic,
    article: GuardianArticle,
) -> PipelineResult:
    brief = await extractor.extract(client, article)
    copy = await editor.write_copy(client, brief)
    design = await art_director.direct(client, brief, copy)

    spec = CardSpec(
        copy=copy,
        design=design,
        source_url=article.url,
        pull_quote=brief.pull_quote,
    )
    return PipelineResult(spec=spec, brief=brief, copy=copy, design=design)
