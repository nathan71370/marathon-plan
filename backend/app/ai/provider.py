"""What the AI providers share: the call, the defaults, the one error raised.

The key belongs to the account (Settings → AI). An Anthropic key starts with
`sk-ant-`; anything else is taken as the key of an OpenAI-compatible service.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Provider = Literal["anthropic", "openai"]

# no_key / unreadable_key / nothing_to_recalculate / already_running are raised
# before any call; the others describe what the service answered.
AiErrorCode = Literal[
    "no_key", "unreadable_key", "bad_key", "bad_model", "quota",
    "refused", "unreachable", "invalid_answer",
]

DEFAULTS: dict[str, dict[str, str]] = {
    "anthropic": {"model": "claude-opus-5-5", "base_url": "https://api.anthropic.com"},
    "openai": {"model": "openai/gpt-oss-120b", "base_url": "https://api.groq.com/openai/v1"},
}

# One attempt, no retry: a retry would be a second paid generation.
REQUEST_TIMEOUT_S = 240.0
# The whole call, whatever happens inside the client.
DEADLINE_S = 300.0


class AiFailure(Exception):
    """Why the AI service gave no usable answer. Never carries the key nor the
    service's own words."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class AiCall:
    api_key: str
    base_url: str | None
    model: str | None
    system: str
    user: str
    # JSON schema of the answer (strict: every object closed, every key required)
    schema: dict
    # "high" for the real work, "low" for the connection test
    effort: str = "high"
    max_tokens: int = 64000


def provider_of_key(api_key: str) -> Provider:
    return "anthropic" if api_key.startswith("sk-ant-") else "openai"


async def ask(call: AiCall) -> dict:
    """Send the call to the key's provider; the parsed JSON answer, or AiFailure."""
    import asyncio

    if provider_of_key(call.api_key) == "anthropic":
        from app.ai.anthropic_client import ask_anthropic as fn
    else:
        from app.ai.openai_client import ask_openai as fn
    try:
        return await asyncio.wait_for(fn(call), timeout=DEADLINE_S)
    except TimeoutError as e:
        raise AiFailure("unreachable") from e
