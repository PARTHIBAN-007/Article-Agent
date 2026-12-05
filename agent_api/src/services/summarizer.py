from __future__ import annotations

from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from src.clients import ChatClient, get_chat_client
from src.config import Settings, get_settings
from src.db.models import ChatMessage, ChatSession
from src.db.queries import update_chat_session_summary

_KEEP_RECENT_MESSAGES = 4


def get_active_context_window(settings: Settings | None = None) -> int:
    """Return the configured context window for the active chat provider."""
    cfg = settings or get_settings()
    windows = {
        "openrouter": cfg.openrouter_context_window,
        "groq": cfg.groq_context_window,
        "ollama": cfg.ollama_chat_context_window,
    }
    return windows.get(cfg.chat_provider, cfg.openrouter_context_window)


def estimate_tokens(messages: list[dict[str, str]]) -> int:
    """Estimate token count for a list of chat messages (~4 chars/token + framing)."""
    return sum(max(1, len(msg.get("content", "")) // 4) + 4 for msg in messages)


def _format_summary_message(summary: str) -> dict[str, str]:
    return {
        "role": "system",
        "content": f"Conversation summary so far:\n{summary}",
    }


async def _summarize_turns(
    *,
    previous_summary: str | None,
    turns: list[ChatMessage],
    chat_client: ChatClient,
) -> str:
    transcript = "\n".join(f"{row.role.upper()}: {row.content}" for row in turns)
    prompt_parts = [
        "Summarize the conversation concisely so an assistant can continue seamlessly.",
        "Preserve key facts, user preferences, decisions, and any cited article titles or URLs.",
    ]
    if previous_summary:
        prompt_parts.append(f"Existing summary:\n{previous_summary}")
    prompt_parts.append(f"New turns to fold into the summary:\n{transcript}")

    tokens: list[str] = []
    async for event in chat_client.stream_turn(
        [
            {"role": "system", "content": "You produce accurate, concise conversation summaries."},
            {"role": "user", "content": "\n\n".join(prompt_parts)},
        ],
        tools=None,
    ):
        if event["type"] == "token":
            tokens.append(event["content"])
    return "".join(tokens).strip()


async def prepare_llm_history(
    db: AsyncSession,
    *,
    chat_session: ChatSession,
    prior_rows: list[ChatMessage],
    current_message: str,
    system_prompt: str = "",
    chat_client: ChatClient | None = None,
) -> list[dict[str, str]]:
    """Build LLM history from rolling summary + unsummarized turns, summarizing at 75% context."""
    settings = get_settings()
    valid_rows = [row for row in prior_rows if row.role in {"user", "assistant"}]
    summarized_count = max(0, min(chat_session.summarized_message_count or 0, len(valid_rows)))
    unsummarized = valid_rows[summarized_count:]

    history: list[dict[str, str]] = []
    if chat_session.summary:
        history.append(_format_summary_message(chat_session.summary))
    history.extend({"role": row.role, "content": row.content} for row in unsummarized)

    context_window = get_active_context_window(settings)
    threshold = int(context_window * settings.context_summarize_ratio)
    estimated = estimate_tokens(
        [
            {"role": "system", "content": system_prompt},
            *history,
            {"role": "user", "content": current_message},
        ]
    )

    if estimated < threshold or len(unsummarized) <= _KEEP_RECENT_MESSAGES:
        return history

    to_summarize = unsummarized[:-_KEEP_RECENT_MESSAGES]
    recent = unsummarized[-_KEEP_RECENT_MESSAGES:]
    active_client = chat_client if chat_client is not None else get_chat_client()

    logger.info(
        "Context threshold reached ({}/{} tokens); summarizing {} older messages | session_id={}",
        estimated,
        threshold,
        len(to_summarize),
        chat_session.id,
    )
    try:
        new_summary = await _summarize_turns(
            previous_summary=chat_session.summary,
            turns=to_summarize,
            chat_client=active_client,
        )
    except Exception:
        logger.exception("Auto-summarization failed; continuing with unsummarized history")
        return history

    if not new_summary:
        return history

    new_count = summarized_count + len(to_summarize)
    await update_chat_session_summary(
        db,
        chat_session.id,
        chat_session.user_id,
        summary=new_summary,
        summarized_message_count=new_count,
    )
    await db.commit()

    return [
        _format_summary_message(new_summary),
        *[{"role": row.role, "content": row.content} for row in recent],
    ]
