from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any, Protocol, runtime_checkable

import httpx
from loguru import logger

from src.observability import observe_span


@runtime_checkable
class ChatClient(Protocol):
    """Protocol interface for streaming chat-completion clients."""

    @property
    def model_name(self) -> str:
        """Name of the primary chat model."""
        ...

    def stream_turn(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        prompt_client: Any = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Stream one assistant turn, yielding token or tool_calls events."""
        ...

    def stream(self, messages: list[dict[str, Any]]) -> AsyncIterator[str]:
        """Stream plain text tokens for a chat turn."""
        ...


class OpenRouterChatClient:
    """OpenRouter chat client with 402 token trimming and 402/429 model fallback."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model_name: str,
        max_tokens: int = 512,
        fallback_models: list[str] | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model_name
        self._max_tokens = max_tokens
        self._fallback_models = list(fallback_models or [])

    @property
    def model_name(self) -> str:
        return self._model

    async def stream_turn(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        prompt_client: Any = None,
    ) -> AsyncIterator[dict[str, Any]]:
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "max_tokens": self._max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        tool_calls_by_index: dict[int, dict[str, Any]] = {}
        text_parts: list[str] = []
        fallback_index = 0
        usage_details: dict[str, int] | None = None
        completion_start_time: datetime | None = None

        with observe_span(
            "openrouter-completion",
            as_type="generation",
            input=messages,
            model=payload["model"],
            model_parameters={"max_tokens": payload["max_tokens"], "stream": True},
            prompt=prompt_client,
        ) as gen_obs:
            try:
                for attempt in range(len(self._fallback_models) + 4):
                    try:
                        async with httpx.AsyncClient(timeout=httpx.Timeout(180.0)) as client:
                            async with client.stream(
                                "POST",
                                f"{self._base_url}/chat/completions",
                                headers={
                                    "Authorization": f"Bearer {self._api_key}",
                                    "Content-Type": "application/json",
                                },
                                json=payload,
                            ) as response:
                                if response.is_error:
                                    await response.aread()
                                if response.status_code == 402 and not text_parts and not tool_calls_by_index:
                                    match = re.search(r"can only afford (\d+)", response.text)
                                    affordable = int(match.group(1)) if match else 0
                                    if affordable >= 128 and payload["max_tokens"] > affordable - 16:
                                        payload["max_tokens"] = affordable - 16
                                        logger.warning("OpenRouter 402; retrying with max_tokens={}", payload["max_tokens"])
                                        continue
                                    if fallback_index < len(self._fallback_models):
                                        next_model = self._fallback_models[fallback_index]
                                        fallback_index += 1
                                        logger.warning("OpenRouter credits low (402); falling back to {}", next_model)
                                        payload["model"] = next_model
                                        payload["max_tokens"] = self._max_tokens
                                        gen_obs.update(model=next_model)
                                        continue
                                if response.status_code == 429 and not text_parts and not tool_calls_by_index:
                                    if fallback_index < len(self._fallback_models):
                                        next_model = self._fallback_models[fallback_index]
                                        fallback_index += 1
                                        logger.warning("OpenRouter 429 on {}; falling back to {}", payload["model"], next_model)
                                        payload["model"] = next_model
                                        payload["max_tokens"] = self._max_tokens
                                        gen_obs.update(model=next_model)
                                        continue
                                response.raise_for_status()

                                async for line in response.aiter_lines():
                                    if not line.startswith("data:"):
                                        continue
                                    raw = line[5:].strip()
                                    if not raw or raw == "[DONE]":
                                        break
                                    try:
                                        data = json.loads(raw)
                                    except json.JSONDecodeError:
                                        continue

                                    raw_usage = data.get("usage")
                                    if isinstance(raw_usage, dict):
                                        prompt_tokens = int(raw_usage.get("prompt_tokens") or 0)
                                        completion_tokens = int(raw_usage.get("completion_tokens") or 0)
                                        total_tokens = int(raw_usage.get("total_tokens") or (prompt_tokens + completion_tokens))
                                        usage_details = {
                                            "input": prompt_tokens,
                                            "output": completion_tokens,
                                            "total": total_tokens,
                                        }

                                    choices = data.get("choices") or []
                                    if not choices:
                                        continue
                                    delta = choices[0].get("delta") or {}

                                    content = delta.get("content")
                                    if content:
                                        if completion_start_time is None:
                                            completion_start_time = datetime.now(timezone.utc)
                                        text_parts.append(content)
                                        if not tool_calls_by_index:
                                            yield {"type": "token", "content": content}

                                    for tc_delta in delta.get("tool_calls") or []:
                                        if completion_start_time is None:
                                            completion_start_time = datetime.now(timezone.utc)
                                        idx = int(tc_delta.get("index", 0))
                                        entry = tool_calls_by_index.setdefault(
                                            idx,
                                            {
                                                "id": "",
                                                "type": "function",
                                                "function": {"name": "", "arguments": ""},
                                            },
                                        )
                                        if tc_delta.get("id"):
                                            entry["id"] = tc_delta["id"]
                                        if tc_delta.get("type"):
                                            entry["type"] = tc_delta["type"]
                                        fn = tc_delta.get("function") or {}
                                        if fn.get("name"):
                                            entry["function"]["name"] += fn["name"]
                                        if fn.get("arguments"):
                                            entry["function"]["arguments"] += fn["arguments"]
                        break
                    except (httpx.ConnectError, httpx.ConnectTimeout):
                        if attempt >= len(self._fallback_models) + 3 or text_parts or tool_calls_by_index:
                            raise
                        await asyncio.sleep(0.5 * (attempt + 1))

                ordered = [tool_calls_by_index[idx] for idx in sorted(tool_calls_by_index)] if tool_calls_by_index else []
                output_payload: Any = (
                    {"content": "".join(text_parts), "tool_calls": ordered}
                    if ordered
                    else "".join(text_parts)
                )
                gen_obs.update(
                    model=payload["model"],
                    output=output_payload,
                    completion_start_time=completion_start_time,
                    usage_details=usage_details,
                )

                if ordered:
                    yield {
                        "type": "tool_calls",
                        "tool_calls": ordered,
                        "content": "".join(text_parts),
                    }
            except Exception as exc:
                gen_obs.update(level="ERROR", status_message=str(exc))
                raise

    async def stream(self, messages: list[dict[str, Any]]) -> AsyncIterator[str]:
        async for event in self.stream_turn(messages):
            if event["type"] == "token":
                yield event["content"]


class GroqChatClient:
    """Groq OpenAI-compatible chat client."""

    def __init__(
        self,
        *,
        base_url: str = "https://api.groq.com/openai/v1",
        api_key: str,
        model_name: str,
        max_tokens: int = 1024,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model_name
        self._max_tokens = max_tokens

    @property
    def model_name(self) -> str:
        return self._model

    async def stream_turn(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        prompt_client: Any = None,
    ) -> AsyncIterator[dict[str, Any]]:
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "max_tokens": self._max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        tool_calls_by_index: dict[int, dict[str, Any]] = {}
        text_parts: list[str] = []
        usage_details: dict[str, int] | None = None
        completion_start_time: datetime | None = None

        with observe_span(
            "groq-completion",
            as_type="generation",
            input=messages,
            model=self._model,
            model_parameters={"max_tokens": self._max_tokens, "stream": True},
            prompt=prompt_client,
        ) as gen_obs:
            try:
                for attempt in range(3):
                    try:
                        async with httpx.AsyncClient(timeout=httpx.Timeout(180.0)) as client:
                            async with client.stream(
                                "POST",
                                f"{self._base_url}/chat/completions",
                                headers={
                                    "Authorization": f"Bearer {self._api_key}",
                                    "Content-Type": "application/json",
                                },
                                json=payload,
                            ) as response:
                                if response.is_error:
                                    await response.aread()
                                if response.status_code == 429 and not text_parts and not tool_calls_by_index and attempt < 2:
                                    logger.warning("Groq 429 on {}; retrying", self._model)
                                    await asyncio.sleep(0.5 * (attempt + 1))
                                    continue
                                response.raise_for_status()

                                async for line in response.aiter_lines():
                                    if not line.startswith("data:"):
                                        continue
                                    raw = line[5:].strip()
                                    if not raw or raw == "[DONE]":
                                        break
                                    try:
                                        data = json.loads(raw)
                                    except json.JSONDecodeError:
                                        continue

                                    raw_usage = data.get("usage")
                                    if isinstance(raw_usage, dict):
                                        prompt_tokens = int(raw_usage.get("prompt_tokens") or 0)
                                        completion_tokens = int(raw_usage.get("completion_tokens") or 0)
                                        total_tokens = int(raw_usage.get("total_tokens") or (prompt_tokens + completion_tokens))
                                        usage_details = {
                                            "input": prompt_tokens,
                                            "output": completion_tokens,
                                            "total": total_tokens,
                                        }

                                    choices = data.get("choices") or []
                                    if not choices:
                                        continue
                                    delta = choices[0].get("delta") or {}

                                    content = delta.get("content")
                                    if content:
                                        if completion_start_time is None:
                                            completion_start_time = datetime.now(timezone.utc)
                                        text_parts.append(content)
                                        if not tool_calls_by_index:
                                            yield {"type": "token", "content": content}

                                    for tc_delta in delta.get("tool_calls") or []:
                                        if completion_start_time is None:
                                            completion_start_time = datetime.now(timezone.utc)
                                        idx = int(tc_delta.get("index", 0))
                                        entry = tool_calls_by_index.setdefault(
                                            idx,
                                            {
                                                "id": "",
                                                "type": "function",
                                                "function": {"name": "", "arguments": ""},
                                            },
                                        )
                                        if tc_delta.get("id"):
                                            entry["id"] = tc_delta["id"]
                                        if tc_delta.get("type"):
                                            entry["type"] = tc_delta["type"]
                                        fn = tc_delta.get("function") or {}
                                        if fn.get("name"):
                                            entry["function"]["name"] += fn["name"]
                                        if fn.get("arguments"):
                                            entry["function"]["arguments"] += fn["arguments"]
                        break
                    except (httpx.ConnectError, httpx.ConnectTimeout):
                        if attempt >= 2 or text_parts or tool_calls_by_index:
                            raise
                        await asyncio.sleep(0.5 * (attempt + 1))

                ordered = [tool_calls_by_index[idx] for idx in sorted(tool_calls_by_index)] if tool_calls_by_index else []
                output_payload: Any = (
                    {"content": "".join(text_parts), "tool_calls": ordered}
                    if ordered
                    else "".join(text_parts)
                )
                gen_obs.update(
                    model=self._model,
                    output=output_payload,
                    completion_start_time=completion_start_time,
                    usage_details=usage_details,
                )

                if ordered:
                    yield {
                        "type": "tool_calls",
                        "tool_calls": ordered,
                        "content": "".join(text_parts),
                    }
            except Exception as exc:
                gen_obs.update(level="ERROR", status_message=str(exc))
                raise

    async def stream(self, messages: list[dict[str, Any]]) -> AsyncIterator[str]:
        async for event in self.stream_turn(messages):
            if event["type"] == "token":
                yield event["content"]


class OllamaChatClient:
    """Local Ollama OpenAI-compatible chat client."""

    def __init__(
        self,
        *,
        base_url: str,
        model_name: str,
        max_tokens: int = 1024,
    ) -> None:
        cleaned = base_url.rstrip("/")
        self._base_url = cleaned if cleaned.endswith("/v1") else f"{cleaned}/v1"
        self._model = model_name
        self._max_tokens = max_tokens

    @property
    def model_name(self) -> str:
        return self._model

    async def stream_turn(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        prompt_client: Any = None,
    ) -> AsyncIterator[dict[str, Any]]:
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "max_tokens": self._max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        tool_calls_by_index: dict[int, dict[str, Any]] = {}
        text_parts: list[str] = []
        usage_details: dict[str, int] | None = None
        completion_start_time: datetime | None = None

        with observe_span(
            "ollama-completion",
            as_type="generation",
            input=messages,
            model=self._model,
            model_parameters={"max_tokens": self._max_tokens, "stream": True},
            prompt=prompt_client,
        ) as gen_obs:
            try:
                for attempt in range(3):
                    try:
                        async with httpx.AsyncClient(timeout=httpx.Timeout(180.0)) as client:
                            async with client.stream(
                                "POST",
                                f"{self._base_url}/chat/completions",
                                headers={"Content-Type": "application/json"},
                                json=payload,
                            ) as response:
                                if response.is_error:
                                    await response.aread()
                                response.raise_for_status()

                                async for line in response.aiter_lines():
                                    if not line.startswith("data:"):
                                        continue
                                    raw = line[5:].strip()
                                    if not raw or raw == "[DONE]":
                                        break
                                    try:
                                        data = json.loads(raw)
                                    except json.JSONDecodeError:
                                        continue

                                    raw_usage = data.get("usage")
                                    if isinstance(raw_usage, dict):
                                        prompt_tokens = int(raw_usage.get("prompt_tokens") or 0)
                                        completion_tokens = int(raw_usage.get("completion_tokens") or 0)
                                        total_tokens = int(raw_usage.get("total_tokens") or (prompt_tokens + completion_tokens))
                                        usage_details = {
                                            "input": prompt_tokens,
                                            "output": completion_tokens,
                                            "total": total_tokens,
                                        }

                                    choices = data.get("choices") or []
                                    if not choices:
                                        continue
                                    delta = choices[0].get("delta") or {}

                                    content = delta.get("content")
                                    if content:
                                        if completion_start_time is None:
                                            completion_start_time = datetime.now(timezone.utc)
                                        text_parts.append(content)
                                        if not tool_calls_by_index:
                                            yield {"type": "token", "content": content}

                                    for tc_delta in delta.get("tool_calls") or []:
                                        if completion_start_time is None:
                                            completion_start_time = datetime.now(timezone.utc)
                                        idx = int(tc_delta.get("index", 0))
                                        entry = tool_calls_by_index.setdefault(
                                            idx,
                                            {
                                                "id": "",
                                                "type": "function",
                                                "function": {"name": "", "arguments": ""},
                                            },
                                        )
                                        if tc_delta.get("id"):
                                            entry["id"] = tc_delta["id"]
                                        if tc_delta.get("type"):
                                            entry["type"] = tc_delta["type"]
                                        fn = tc_delta.get("function") or {}
                                        if fn.get("name"):
                                            entry["function"]["name"] += fn["name"]
                                        if fn.get("arguments"):
                                            entry["function"]["arguments"] += fn["arguments"]
                        break
                    except (httpx.ConnectError, httpx.ConnectTimeout):
                        if attempt >= 2 or text_parts or tool_calls_by_index:
                            raise
                        await asyncio.sleep(0.5 * (attempt + 1))

                ordered = [tool_calls_by_index[idx] for idx in sorted(tool_calls_by_index)] if tool_calls_by_index else []
                output_payload: Any = (
                    {"content": "".join(text_parts), "tool_calls": ordered}
                    if ordered
                    else "".join(text_parts)
                )
                gen_obs.update(
                    model=self._model,
                    output=output_payload,
                    completion_start_time=completion_start_time,
                    usage_details=usage_details,
                )

                if ordered:
                    yield {
                        "type": "tool_calls",
                        "tool_calls": ordered,
                        "content": "".join(text_parts),
                    }
            except Exception as exc:
                gen_obs.update(level="ERROR", status_message=str(exc))
                raise

    async def stream(self, messages: list[dict[str, Any]]) -> AsyncIterator[str]:
        async for event in self.stream_turn(messages):
            if event["type"] == "token":
                yield event["content"]
