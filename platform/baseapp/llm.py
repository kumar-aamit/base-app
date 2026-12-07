"""OpenAI-compatible chat completions over httpx. No SDK."""
import json
import re
import time

import httpx

from .config import ModelEndpoint

FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.S)
THINK = re.compile(r"<think>.*?</think>\s*", re.S)


class ModelError(Exception):
    pass


def example_of(schema: dict):
    """A filled-in example of a JSON Schema; small models copy a raw schema instead of filling it."""
    kind = schema.get("type")
    if kind == "object":
        return {key: example_of(sub) for key, sub in schema.get("properties", {}).items()}
    if kind == "array":
        return [example_of(schema.get("items", {}))]
    if kind == "integer":
        return schema.get("minimum", 0)
    return "..."


def _tokens(body: dict, content: str) -> int:
    """Tokens the call used, from usage; estimated at 4 characters a token if the server sends none."""
    usage = body.get("usage") if isinstance(body, dict) else None
    if isinstance(usage, dict) and isinstance(usage.get("total_tokens"), int):
        return usage["total_tokens"]
    return max(1, len(content) // 4)


def _not_json(tier: str, content: str, finish: str | None) -> ModelError:
    shown = repr(content) if len(content) <= 240 else f"{content[:120]!r} ... {content[-120:]!r}"
    cut = "; it stopped at the output token limit" if finish == "length" else ""
    return ModelError(f"the {tier} model did not return JSON ({len(content)} characters{cut}): {shown}")


async def _post(client: httpx.AsyncClient, endpoint: ModelEndpoint, api_key: str | None, payload: dict,
                tier: str, timeout: float) -> tuple[str, int, int, str | None]:
    if not endpoint.configured:
        raise ModelError(f"the {tier} model is not configured; set LLM_{tier.upper()}_URL and LLM_{tier.upper()}_MODEL")
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    start = time.perf_counter()
    try:
        response = await client.post(f"{endpoint.url}/chat/completions", json=payload, headers=headers, timeout=timeout)
    except httpx.TimeoutException:
        raise ModelError(f"the {tier} model did not answer within {timeout:g} s") from None
    except httpx.HTTPError as exc:
        raise ModelError(f"the {tier} model is unreachable ({type(exc).__name__})") from None
    ms = round((time.perf_counter() - start) * 1000)
    if response.status_code != 200:
        raise ModelError(f"the {tier} model returned HTTP {response.status_code}: {response.text[:500]}")
    try:
        body = response.json()
        content = body["choices"][0]["message"]["content"] or ""
        finish = body["choices"][0].get("finish_reason")
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise ModelError(f"the {tier} model sent a reply in an unexpected shape") from None
    return THINK.sub("", content).strip(), ms, _tokens(body, content), finish


async def complete_json(
    client: httpx.AsyncClient,
    endpoint: ModelEndpoint,
    api_key: str | None,
    messages: list[dict],
    schema: dict,
    *,
    reasoning: bool,
    tier: str,
    timeout: float = 120.0,
) -> tuple[dict, int, int]:
    """One structured answer: (the parsed JSON, model ms, tokens used)."""
    if endpoint.json_mode != "schema":
        shape = json.dumps(example_of(schema))
        last = messages[-1]
        messages = [*messages[:-1], {**last, "content": f"{last['content']}\n\nReply with only one JSON object with "
                                                        f"exactly these keys, filled in with your answer, and no other "
                                                        f"text. Every list may have as many items as needed:\n{shape}"}]
    payload = {
        "model": endpoint.model,
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": 4096,
    }
    if endpoint.json_mode == "schema":
        payload["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}
    elif endpoint.json_mode == "object":
        payload["response_format"] = {"type": "json_object"}
    if not reasoning:
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    content, ms, tokens, finish = await _post(client, endpoint, api_key, payload, tier, timeout)
    fenced = FENCE.match(content)
    if fenced:
        content = fenced.group(1)
    try:
        return json.loads(content), ms, tokens
    except ValueError:
        pass
    start, end = content.find("{"), content.rfind("}")
    try:
        return json.loads(content[start:end + 1]), ms, tokens
    except ValueError:
        raise _not_json(tier, content, finish) from None


async def complete_text(
    client: httpx.AsyncClient,
    endpoint: ModelEndpoint,
    api_key: str | None,
    messages: list[dict],
    *,
    tier: str,
    max_tokens: int = 256,
    timeout: float = 60.0,
) -> tuple[str, int, int]:
    """A short plain-text answer, used by the status page: (text, model ms, tokens used)."""
    payload = {
        "model": endpoint.model,
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": max_tokens,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    content, ms, tokens, _ = await _post(client, endpoint, api_key, payload, tier, timeout)
    return content, ms, tokens
