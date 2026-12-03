from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from typing import Any

import httpx
from loguru import logger

from src.config import get_settings


class ChatClient:
    def __init__(self) -> None:
        settings = get_settings()
        self._base_url = settings.OPENROUTER_BASE_URL.rstrip("/")
        self._api_key = settings.OPENROUTER_API_KEY
        self._model = settings.OPENROUTER_MODEL_NAME
        self._max_tokens = settings.OPENROUTER_MAX_TOKENS
        self._fallback_models = list(settings.OPENROUTER_FALLBACK_MODELS)

    async def stream_turn(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "max_tokens": self._max_tokens,
            "stream": True,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        tool_calls_by_index: dict[int, dict[str, Any]] = {}
        text_parts: list[str] = []
        fallback_index = 0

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
                                continue
                        if response.status_code == 429 and not text_parts and not tool_calls_by_index:
                            if fallback_index < len(self._fallback_models):
                                next_model = self._fallback_models[fallback_index]
                                fallback_index += 1
                                logger.warning("OpenRouter 429 on {}; falling back to {}", payload["model"], next_model)
                                payload["model"] = next_model
                                payload["max_tokens"] = self._max_tokens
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

                            choices = data.get("choices") or []
                            if not choices:
                                continue
                            delta = choices[0].get("delta") or {}

                            content = delta.get("content")
                            if content:
                                text_parts.append(content)
                                if not tool_calls_by_index:
                                    yield {"type": "token", "content": content}

                            for tc_delta in delta.get("tool_calls") or []:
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

        if tool_calls_by_index:
            ordered = [tool_calls_by_index[idx] for idx in sorted(tool_calls_by_index)]
            yield {
                "type": "tool_calls",
                "tool_calls": ordered,
                "content": "".join(text_parts),
            }

    async def stream(self, messages: list[dict[str, Any]]) -> AsyncIterator[str]:
        async for event in self.stream_turn(messages):
            if event["type"] == "token":
                yield event["content"]
