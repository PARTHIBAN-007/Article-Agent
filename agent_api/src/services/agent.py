from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any
import uuid

from loguru import logger
from mcp import Client
from mcp.types import CallToolResult, Tool as MCPTool

from src.clients import ChatClient, get_chat_client
from src.config import get_settings
from src.mcp_server import mcp
from src.mcp_server.publications import current_user_id
from src.observability import get_managed_prompt, observe_span

SYSTEM_PROMPT = (
    "You are Article Assistant, a helpful, neutral research assistant whose answers are grounded in the user's stored library of publications and articles.\n\n"
    "How to handle questions:\n"
    "- For pure greetings or simple conversational remarks (e.g., 'hello', 'thanks'), respond warmly and directly.\n"
    "- For any topic, factual, comparative, or opinion-style question (for example, 'which is better, X or Y?'), check the library with `search_knowledge` first rather than answering from general memory. If stored articles discuss the topic, summarize and explain what those specific articles say.\n"
    "- Use `list_publications` to show subscribed feeds/publications, `list_articles` to browse stored articles (optionally by topic), and `add_publication` only when the user explicitly asks to add or subscribe to a feed URL.\n\n"
    "Grounding, tone & neutrality:\n"
    "- Keep every factual claim grounded in the retrieved passages and cite sources inline as clickable Markdown links `[Article Title](url)`. Never invent titles, URLs, or facts.\n"
    "- If the library has no relevant articles or passages for a question—or if the request falls outside the stored library—gently and fluently let the user know that your purpose is to assist using their saved articles and that you didn't find anything on that topic in the library yet (you can warmly offer to search another angle or add a feed if they'd like).\n"
    "- Always maintain a polite, fluent, respectful, and unbiased tone—never harsh, dismissive, or discriminatory.\n"
    "- Format grounded answers in clean GitHub-flavored Markdown."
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
    user_id: uuid.UUID | None = None,
    max_steps: int | None = None,
    chat_client: ChatClient | None = None,
) -> AsyncIterator[dict[str, Any]]:
    token = current_user_id.set(user_id)
    try:
        async for item in _run_agent_stream_inner(
            history,
            current_message=current_message,
            max_steps=max_steps,
            chat_client=chat_client,
        ):
            yield item
    finally:
        current_user_id.reset(token)


async def _run_agent_stream_inner(
    history: list[dict[str, str]],
    *,
    current_message: str,
    max_steps: int | None = None,
    chat_client: ChatClient | None = None,
) -> AsyncIterator[dict[str, Any]]:
    settings = get_settings()
    steps = max_steps if max_steps is not None else settings.agent_max_steps
    system_prompt, prompt_client = get_managed_prompt(
        name=settings.langfuse_prompt_name,
        fallback=SYSTEM_PROMPT,
        label=settings.langfuse_prompt_label,
        cache_ttl_seconds=settings.langfuse_prompt_cache_ttl_s,
    )
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        *history,
        {"role": "user", "content": current_message},
    ]

    sources_by_key: dict[str, dict[str, str]] = {}
    retrieved_ids: list[str] = []
    total_tool_calls = 0
    active_chat_client = chat_client if chat_client is not None else get_chat_client()
    logger.info(
        "Agent started | history_turns={} | prompt_source={} | prompt_version={}",
        len(history),
        "langfuse" if prompt_client is not None else "local",
        getattr(prompt_client, "version", None),
    )

    with observe_span(
        "article-agent",
        as_type="agent",
        input={"current_message": current_message, "history_length": len(history)},
    ) as agent_obs:
        async with Client(mcp) as mcp_client:
            with observe_span("mcp-list-tools", as_type="span") as tools_obs:
                tools_result = await mcp_client.list_tools()
                llm_tools = mcp_tools_to_openai(tools_result.tools)
                tools_obs.update(output={"tool_count": len(llm_tools)})

            for step in range(steps):
                tool_calls: list[dict[str, Any]] = []
                step_tokens: list[str] = []

                async for event in active_chat_client.stream_turn(
                    messages,
                    tools=llm_tools,
                    prompt_client=prompt_client,
                ):
                    if event["type"] == "token":
                        step_tokens.append(event["content"])
                        yield {"type": "token", "content": event["content"]}
                    elif event["type"] == "tool_calls":
                        tool_calls = event["tool_calls"]

                if not tool_calls:
                    answer = "".join(step_tokens)
                    logger.info(
                        "Agent completed | steps={} | total_tool_calls={} | retrieved_passages={}",
                        step + 1,
                        total_tool_calls,
                        len(retrieved_ids),
                    )
                    agent_obs.update(
                        output={
                            "answer": answer,
                            "retrieved_ids": retrieved_ids,
                            "steps": step + 1,
                            "tool_calls_count": total_tool_calls,
                        },
                    )
                    yield {
                        "type": "done",
                        "answer": answer,
                        "retrieved_ids": retrieved_ids or None,
                        "steps": step + 1,
                        "tool_calls_count": total_tool_calls,
                    }
                    return

                total_tool_calls += len(tool_calls)
                logger.info("Agent step {} requesting {} tool call(s)", step + 1, len(tool_calls))

                messages.append(
                    {
                        "role": "assistant",
                        "content": "".join(step_tokens) or None,
                        "tool_calls": tool_calls,
                    }
                )

                sources_changed = False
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
                    with observe_span(f"mcp-tool:{name}", as_type="tool", input=parsed_args) as tool_obs:
                        try:
                            result = await mcp_client.call_tool(name, parsed_args)
                            payload = _extract_tool_payload(result)
                            if result.is_error:
                                tool_content = json.dumps({"error": payload}, ensure_ascii=False)
                                tool_obs.update(output={"error": payload}, level="ERROR")
                            else:
                                if _collect_sources(name, payload, sources_by_key, retrieved_ids):
                                    sources_changed = True
                                tool_content = json.dumps(payload, ensure_ascii=False)
                                tool_obs.update(
                                    output=payload if not isinstance(payload, list) else {"result_count": len(payload)},
                                )
                        except Exception as exc:
                            logger.exception("MCP tool call failed | name={}", name)
                            tool_content = json.dumps({"error": str(exc)}, ensure_ascii=False)
                            tool_obs.update(level="ERROR", status_message=str(exc))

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

        # Final tool-free synthesis turn when max_steps is reached with pending tool_calls.
        logger.info("Agent reached max_steps={}; running final tool-free synthesis", steps)
        messages.append(
            {
                "role": "system",
                "content": (
                    "You have reached the maximum tool-calling steps. "
                    "Using only the tool results and conversation gathered so far, "
                    "provide a complete final answer without calling any more tools."
                ),
            }
        )
        synthesis_tokens: list[str] = []
        async for event in active_chat_client.stream_turn(
            messages,
            tools=None,
            prompt_client=prompt_client,
        ):
            if event["type"] == "token":
                synthesis_tokens.append(event["content"])
                yield {"type": "token", "content": event["content"]}

        answer = "".join(synthesis_tokens)
        agent_obs.update(
            output={
                "answer": answer,
                "retrieved_ids": retrieved_ids,
                "steps": steps + 1,
                "tool_calls_count": total_tool_calls,
                "synthesized": True,
            },
        )
        yield {
            "type": "done",
            "answer": answer,
            "retrieved_ids": retrieved_ids or None,
            "steps": steps + 1,
            "tool_calls_count": total_tool_calls,
        }
