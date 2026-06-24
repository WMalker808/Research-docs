"""Shared plumbing for the agents.

Every agent is a single Claude call with its own system prompt and its own
structured-output schema. This helper centralises the call so each agent file
stays focused on *what it does*, not on SDK mechanics.

We use the Anthropic Python SDK's ``messages.parse`` helper, which constrains
the response to a Pydantic schema and returns a validated instance — so each
agent hands the next a typed object, not loose JSON.
"""

from __future__ import annotations

from typing import TypeVar

from anthropic import AsyncAnthropic
from pydantic import BaseModel

# Opus 4.8 — the most capable current model. The agents do genuine reasoning
# (rewriting copy in-voice, choosing a design), so we don't downgrade.
MODEL = "claude-opus-4-8"

T = TypeVar("T", bound=BaseModel)


async def run_agent(
    client: AsyncAnthropic,
    *,
    system: str,
    user: str,
    schema: type[T],
    max_tokens: int = 2048,
    thinking: bool = False,
) -> T:
    """Run one agent: system prompt + user message -> validated ``schema`` instance."""
    kwargs: dict = {
        "model": MODEL,
        "max_tokens": max_tokens,
        "system": system,
        "messages": [{"role": "user", "content": user}],
        "output_format": schema,
    }
    if thinking:
        # Adaptive thinking helps the creative/judgement agents (editor, art
        # director). Extraction is mechanical, so it leaves this off.
        kwargs["thinking"] = {"type": "adaptive"}

    response = await client.messages.parse(**kwargs)
    parsed = response.parsed_output
    if parsed is None:  # refusal or schema miss
        raise RuntimeError(
            f"Agent did not return valid {schema.__name__} "
            f"(stop_reason={response.stop_reason}).",
        )
    return parsed
