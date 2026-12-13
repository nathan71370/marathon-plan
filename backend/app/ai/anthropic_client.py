"""Claude, with the account's own Anthropic key, through the official SDK.

A new client for every request: the key must not outlive the call.
"""
from __future__ import annotations

import json
import re

import anthropic

from app.ai.provider import DEFAULTS, REQUEST_TIMEOUT_S, AiCall, AiFailure

# Models that take the server-side refusal fallback.
_FALLBACK_MODELS = re.compile(r"^claude-(fable|mythos|opus-5|sonnet-5-5)")
_MODEL = re.compile(r"^claude-(opus|sonnet|haiku|fable|mythos)-(\d+)(?:-(\d{1,2}))?(?!\d)")


def accepts_effort(model: str) -> bool:
    """Whether a model takes `output_config.effort`: Opus from 4.5, Sonnet from
    4.6, every 5 and later generation; not a name this cannot read."""
    m = _MODEL.match(model)
    if not m:
        return False
    if m.group(1) in ("fable", "mythos"):
        return True
    major = int(m.group(2))
    minor = int(m.group(3)) if m.group(3) else 0
    if major >= 5:
        return True
    if major < 4:
        return False
    return minor >= 5 if m.group(1) == "opus" else minor >= 6


def request_for(call: AiCall) -> dict:
    """The request for a model: same prompt and schema, with only the
    parameters that model accepts."""
    model = call.model or DEFAULTS["anthropic"]["model"]
    output_config: dict = {"format": {"type": "json_schema", "schema": call.schema}}
    if accepts_effort(model):
        output_config["effort"] = call.effort
    params: dict = {
        "model": model,
        "max_tokens": call.max_tokens,
        "output_config": output_config,
        "system": call.system,
        "messages": [{"role": "user", "content": call.user}],
    }
    if _FALLBACK_MODELS.match(model):
        # A refusal on the requested model is retried server-side on the
        # model's default fallback.
        params["betas"] = ["server-side-fallback-2026-07-01"]
        params["fallbacks"] = "default"
    return params


def error_code(err: Exception) -> str:
    if isinstance(err, anthropic.APITimeoutError | anthropic.APIConnectionError):
        return "unreachable"
    if isinstance(err, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        return "bad_key"
    if isinstance(err, anthropic.RateLimitError):
        return "quota"
    if isinstance(err, anthropic.BadRequestError | anthropic.NotFoundError):
        return "bad_model"
    if isinstance(err, anthropic.APIStatusError):
        # an error sent inside the stream carries its type, not its status
        kind = getattr(err, "type", None)
        if kind == "authentication_error" or kind == "permission_error":
            return "bad_key"
        if kind == "rate_limit_error" or kind == "billing_error":
            return "quota"
        if getattr(err, "status_code", None) == 402:
            return "quota"
        return "unreachable"
    return "unreachable"


async def ask_anthropic(call: AiCall, *, http_client=None) -> dict:
    """`http_client` replaces the SDK's HTTP client (tests)."""
    try:
        async with anthropic.AsyncAnthropic(
            api_key=call.api_key,
            base_url=call.base_url or DEFAULTS["anthropic"]["base_url"],
            timeout=REQUEST_TIMEOUT_S,
            max_retries=0,
            http_client=http_client,
        ) as client:
            # Streamed: the answer can be long, a plain request could time out.
            async with client.beta.messages.stream(**request_for(call)) as stream:
                message = await stream.get_final_message()
    except anthropic.APIError as e:
        raise AiFailure(error_code(e)) from None
    except Exception:
        raise AiFailure("unreachable") from None

    if message.stop_reason == "refusal":
        raise AiFailure("refused")
    if message.stop_reason == "max_tokens":
        raise AiFailure("invalid_answer")
    text = "".join(b.text for b in message.content if b.type == "text")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        raise AiFailure("invalid_answer") from None
    if not isinstance(data, dict):
        raise AiFailure("invalid_answer")
    return data
