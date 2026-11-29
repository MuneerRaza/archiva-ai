"""LLM steps of the processing pipeline: summary and overview, via pydantic-ai."""

import re

from pydantic_ai import Agent
from pydantic_ai.capabilities import RetryOnModelErrors
from pydantic_ai.models import Model

from app.services.processing.prompts import (
    _CONTENT_FOCUS_INSTRUCTIONS,
    OVERVIEW_PROMPT,
    OVERVIEW_SYSTEM,
    SUMMARIZE_PROMPTS,
    SUMMARIZE_SYSTEM,
)

MIN_CONTENT_LENGTH = 100

# Models that put reasoning inline in their text (not as a thinking part).
_THINKING_TAGS_RE = re.compile(
    r"<(think|thinking|reasoning)>.*?</\1>", re.DOTALL,
)


async def _complete(model: Model, system: str, prompt: str) -> str:
    agent = Agent(model, instructions=system, capabilities=[RetryOnModelErrors()])
    result = await agent.run(prompt)
    return _THINKING_TAGS_RE.sub("", result.output).strip()


async def generate_summary(
    text: str,
    model: Model,
    length: str = "medium",
    custom_instructions: str = "",
) -> str:
    if len(text.strip()) < MIN_CONTENT_LENGTH:
        return ""
    template = SUMMARIZE_PROMPTS.get(length, SUMMARIZE_PROMPTS["medium"])
    instructions_block = f"\nAdditional instructions: {custom_instructions}\n" if custom_instructions else ""
    prompt = template.format(
        text=text, instructions=instructions_block, content_focus=_CONTENT_FOCUS_INSTRUCTIONS,
    )
    return await _complete(model, SUMMARIZE_SYSTEM, prompt)


async def generate_overview(text: str, model: Model) -> str:
    if len(text.strip()) < MIN_CONTENT_LENGTH:
        return ""
    return await _complete(model, OVERVIEW_SYSTEM, OVERVIEW_PROMPT.format(text=text))
