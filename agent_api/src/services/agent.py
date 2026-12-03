from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

from loguru import logger
from mcp import Client
from mcp.types import CallToolResult, Tool as MCPTool

from src.clients.chat import ChatClient
from src.mcp_server import mcp

SYSTEM_PROMPT = (
    "You are Article Assistant, a research assistant with MCP tools connected to a library of publications and articles.\n"
    "Tool usage rules:\n"
    "- Use `list_publications` when asked what publications or feeds exist in the database.\n"
    "- Use `list_articles` when asked to list, find, or browse articles (optionally filtered by topic).\n"
    "- Use `search_knowledge` whenever the user asks a factual, technical, or explanatory question that might be covered by stored articles (e.g., Terraform, harnesses, RAG, durable agents, context compaction, NVIDIA GTC, etc.).\n"
    "- Use `add_publication` only when the user explicitly asks to add or subscribe to a feed URL.\n"
    "- For pure greetings or conversational chitchat (e.g., 'hello', 'what is your name'), reply directly without calling tools.\n"
    "- Never claim you cannot access the database when tools are available—call the relevant tool first.\n\n"
    "Grounding & formatting rules:\n"
    "- Format your response in clean GitHub-flavored Markdown (headings, bullet lists, bold terms, code blocks where helpful).\n"
    "- When tool results provide articles or passages, ground your answer in that evidence and always refer to and cite the sources inline in the chat response as clickable Markdown links like `[Article Title](url)`.\n"
    "- Never invent article titles, URLs, or publication facts. If a tool returns no matching articles or passages, clearly say the stored library has no matching material for that request."
)


def mcp_tools_to_openai(tools: list[MCPTool]) -> list[dict[str, Any]]:
    converted: list[dict[str, Any]] = []
    for tool in tools:
        schema = tool.input_schema or {"type": "object", "properties": {}}
        converted.append(
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description or "",
                    "parameters": schema,
                },
            }
        )
    return converted


def _extract_tool_payload(result: CallToolResult) -> Any:
    if result.structured_content is not None:
        structured = result.structured_content
        if isinstance(structured, dict) and set(structured.keys()) == {"result"}:
            return structured["result"]
        return structured

    texts: list[str] = []
    for block in result.content:
        text = getattr(block, "text", None)
        if text is not None:
            texts.append(text)
    combined = "\n".join(texts).strip()
    if not combined:
        return None
    try:
        return json.loads(combined)
    except json.JSONDecodeError:
        return combined


def _collect_sources(
    tool_name: str,
    payload: Any,
    sources_by_key: dict[str, dict[str, str]],
    retrieved_ids: list[str],
) -> bool:
    if tool_name not in {"search_knowledge", "list_articles"} or not isinstance(payload, list):
        return False

    added = False
    for item in payload:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        title = str(item.get("title") or url).strip()
        passage_id = item.get("passage_id")
        if passage_id:
            pid_str = str(passage_id)
            if pid_str not in retrieved_ids:
                retrieved_ids.append(pid_str)
        if not url and not title:
            continue
        key = url or title
        if key not in sources_by_key:
            entry: dict[str, str] = {"title": title, "url": url}
            if passage_id:
                entry["passage_id"] = str(passage_id)
            sources_by_key[key] = entry
            added = True
    return added


async def run_agent_stream(
    history: list[dict[str, str]],
    *,
    current_message: str,
    max_steps: int = 6,
) -> AsyncIterator[dict[str, Any]]:
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        *history,
        {"role": "user", "content": current_message},
    ]

    sources_by_key: dict[str, dict[str, str]] = {}
    retrieved_ids: list[str] = []
    chat_client = ChatClient()

    async with Client(mcp) as mcp_client:
        tools_result = await mcp_client.list_tools()
        llm_tools = mcp_tools_to_openai(tools_result.tools)

    for step in range(max_steps):
        tool_calls: list[dict[str, Any]] = []
        step_tokens: list[str] = []

        async for event in chat_client.stream_turn(messages, tools=llm_tools):
            if event["type"] == "token":
                step_tokens.append(event["content"])
                yield {"type": "token", "content": event["content"]}
            elif event["type"] == "tool_calls":
                tool_calls = event["tool_calls"]

        if not tool_calls:
            yield {
                "type": "done",
                "answer": "".join(step_tokens),
                "retrieved_ids": retrieved_ids or None,
            }
            return

        messages.append(
            {
                "role": "assistant",
                "content": "".join(step_tokens) or None,
                "tool_calls": tool_calls,
            }
        )

        sources_changed = False
        async with Client(mcp) as mcp_client:
            for call in tool_calls:
                call_id = call.get("id") or f"call_{step}"
                fn = call.get("function") or {}
                name = fn.get("name", "")
                raw_args = fn.get("arguments") or "{}"
                try:
                    parsed_args = json.loads(raw_args)
                    if not isinstance(parsed_args, dict):
                        parsed_args = {}
                except json.JSONDecodeError:
                    parsed_args = {}

                logger.info("MCP tool call | name={} | args={}", name, parsed_args)
                try:
                    result = await mcp_client.call_tool(name, parsed_args)
                    payload = _extract_tool_payload(result)
                    if result.is_error:
                        tool_content = json.dumps({"error": payload}, ensure_ascii=False)
                    else:
                        if _collect_sources(name, payload, sources_by_key, retrieved_ids):
                            sources_changed = True
                        tool_content = json.dumps(payload, ensure_ascii=False)
                except Exception as exc:
                    logger.exception("MCP tool call failed | name={}", name)
                    tool_content = json.dumps({"error": str(exc)}, ensure_ascii=False)

                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "name": name,
                        "content": tool_content,
                    }
                )

        if sources_changed and sources_by_key:
            yield {"type": "sources", "sources": list(sources_by_key.values())}

    raise RuntimeError("Agent exceeded maximum tool-calling steps without producing a final response.")
