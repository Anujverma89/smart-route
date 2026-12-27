"""Asks a model to choose a tool: a hosted one if LLM_BASE_URL is set, else Ollama."""

import asyncio
import json
from typing import Any

import httpx

from src.config.http_client import http_client
from src.config.settings import get_settings
from src.core.llm import ollama_local

MAX_ATTEMPTS = 3
TIMEOUT_SECONDS = 20.0
MAX_WAIT_SECONDS = 5.0


class ModelError(Exception):
    """The model gave no usable answer. Never contains the prompt."""


async def choose_tool(
    messages: list[dict[str, str]], tools: list[dict[str, Any]]
) -> tuple[str | None, dict[str, Any]]:
    """Return the chosen tool's name and arguments, or (None, {}) if none was chosen."""
    if get_settings().llm_base_url:
        return await _ask_hosted(messages, tools)
    try:
        response = await ollama_local.generate(messages=messages, tools=tools)
    except Exception as exc:
        raise ModelError(f"Ollama failed: {type(exc).__name__}") from exc
    calls = response.message.tool_calls
    if not calls:
        return None, {}
    return calls[0].function.name, dict(calls[0].function.arguments)


async def _ask_hosted(
    messages: list[dict[str, str]], tools: list[dict[str, Any]]
) -> tuple[str | None, dict[str, Any]]:
    """Call any API that follows OpenAI's chat completions format."""
    settings = get_settings()
    headers = {}
    if settings.llm_api_key:
        headers["Authorization"] = f"Bearer {settings.llm_api_key.strip()}"

    problem = ""
    for attempt in range(MAX_ATTEMPTS):
        if attempt:
            await asyncio.sleep(delay)
        delay = 2.0**attempt
        try:
            response = await http_client.post(
                settings.llm_base_url.strip().rstrip("/") + "/chat/completions",
                headers=headers,
                json={
                    "model": settings.llm_model,
                    "messages": messages,
                    "tools": tools,
                    "tool_choice": "required",
                    "temperature": 0,
                },
                timeout=TIMEOUT_SECONDS,
            )
        except httpx.TransportError as exc:
            problem = type(exc).__name__
            continue
        if response.is_success:
            return _read_tool_call(response)
        problem = f"HTTP {response.status_code}"
        if response.status_code == 429:
            wait = response.headers.get("Retry-After", "")
            delay = min(float(wait), MAX_WAIT_SECONDS) if wait.isdecimal() else delay
        elif response.status_code < 500:
            break  # a wrong key, model or request will not fix itself
    raise ModelError(f"The hosted model failed: {problem}")


def _read_tool_call(response: httpx.Response) -> tuple[str | None, dict[str, Any]]:
    try:
        calls = response.json()["choices"][0]["message"].get("tool_calls")
        if not calls:
            return None, {}
        function = calls[0]["function"]
        arguments = json.loads(function.get("arguments") or "{}")
        return function["name"], arguments if isinstance(arguments, dict) else {}
    except (KeyError, IndexError, TypeError, AttributeError, ValueError) as exc:
        raise ModelError("The hosted model sent an unreadable answer") from exc
