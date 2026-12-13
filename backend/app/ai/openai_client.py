"""Any "OpenAI-compatible" chat service, with the account's own key: one plain
HTTPS request. Used for every key that is not an Anthropic one."""
from __future__ import annotations

import json

import httpx

from app.ai.provider import DEFAULTS, REQUEST_TIMEOUT_S, AiCall, AiFailure

MAX_ANSWER_BYTES = 2 * 1024 * 1024


def status_code(status: int) -> str:
    if status in (401, 403):
        return "bad_key"
    if status in (402, 429):
        return "quota"
    if status in (400, 404, 422):
        return "bad_model"
    return "unreachable"


def _parse_object(content: str) -> dict:
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        # Some models wrap the object in prose or a code fence: the outermost
        # braces are tried once.
        start, end = content.find("{"), content.rfind("}")
        if start < 0 or end <= start:
            raise AiFailure("invalid_answer") from None
        try:
            data = json.loads(content[start : end + 1])
        except json.JSONDecodeError:
            raise AiFailure("invalid_answer") from None
    if not isinstance(data, dict):
        raise AiFailure("invalid_answer")
    return data


async def ask_openai(call: AiCall, *, transport: httpx.AsyncBaseTransport | None = None) -> dict:
    base = (call.base_url or DEFAULTS["openai"]["base_url"]).rstrip("/")
    body = {
        "model": call.model or DEFAULTS["openai"]["model"],
        "messages": [
            {
                "role": "system",
                "content": call.system
                + "\n\nAnswer with one JSON object that follows this JSON schema, "
                "and nothing else:\n" + json.dumps(call.schema),
            },
            {"role": "user", "content": call.user},
        ],
        "response_format": {"type": "json_object"},
    }
    try:
        # The key must not follow a redirect anywhere.
        async with httpx.AsyncClient(
            timeout=REQUEST_TIMEOUT_S, follow_redirects=False, transport=transport
        ) as client:
            res = await client.post(
                f"{base}/chat/completions",
                json=body,
                headers={
                    "Authorization": f"Bearer {call.api_key}",
                    "Accept": "application/json",
                    "User-Agent": "marathon-plan",
                },
            )
    except httpx.HTTPError:
        raise AiFailure("unreachable") from None
    if res.status_code != 200:
        raise AiFailure(status_code(res.status_code))
    if len(res.content) > MAX_ANSWER_BYTES:
        raise AiFailure("invalid_answer")
    try:
        data = res.json()
        choice = data["choices"][0]
    except (ValueError, KeyError, IndexError, TypeError):
        raise AiFailure("invalid_answer") from None
    message = choice.get("message") or {}
    if choice.get("finish_reason") == "content_filter" or message.get("refusal"):
        raise AiFailure("refused")
    if choice.get("finish_reason") == "length":
        raise AiFailure("invalid_answer")
    content = message.get("content")
    if not isinstance(content, str):
        raise AiFailure("invalid_answer")
    return _parse_object(content)
