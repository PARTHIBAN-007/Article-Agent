import json
import re
import time
import uuid

import httpx
from fastapi import APIRouter, Body, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from loguru import logger
from pydantic import BaseModel, Field

from src.auth import get_current_user
from src.db.models import ChatSession, User
from src.db.queries import (
    add_chat_message,
    create_chat_session,
    delete_chat_session,
    get_chat_history,
    get_chat_session,
    get_sources_for_passage_ids,
    list_user_sessions,
    touch_chat_session,
    update_chat_session_title,
)
from src.db.session import get_session
from src.observability import (
    current_trace_id,
    flush_langfuse,
    observe_span,
    propagate_trace_context,
    score_trace,
)
from src.services.agent import SYSTEM_PROMPT, run_agent_stream
from src.services.summarizer import prepare_llm_history

router = APIRouter()


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    session_id: uuid.UUID | None = None


class SessionCreateRequest(BaseModel):
    title: str = Field(default="New chat", min_length=1, max_length=255)


def _derive_session_title(message: str) -> str:
    collapsed = " ".join(message.strip().split())
    if len(collapsed) <= 60:
        return collapsed or "New chat"
    return f"{collapsed[:57].rstrip()}..."


def _serialize_session(chat_session: ChatSession) -> dict[str, str]:
    return {
        "session_id": str(chat_session.id),
        "user_id": str(chat_session.user_id),
        "title": chat_session.title,
        "created_at": chat_session.created_at.isoformat(),
        "updated_at": chat_session.updated_at.isoformat(),
    }


@router.get("/sessions")
async def get_sessions(current_user: User = Depends(get_current_user)) -> list[dict[str, str]]:
    async with get_session() as db:
        sessions = await list_user_sessions(db, current_user.id)
        return [_serialize_session(row) for row in sessions]


@router.post("/session", status_code=status.HTTP_201_CREATED)
async def create_session(
    payload: SessionCreateRequest | None = Body(default=None),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    title = payload.title.strip() if payload else "New chat"
    async with get_session() as db:
        chat_session = await create_chat_session(db, current_user.id, title=title or "New chat")
        await db.commit()
        await db.refresh(chat_session)
        return _serialize_session(chat_session)


def _resolve_message_sources(
    retrieved_doc: list[str] | None,
    sources_by_pid: dict[str, dict[str, str]],
) -> list[dict[str, str]]:
    resolved: list[dict[str, str]] = []
    seen_keys: set[str] = set()
    for pid in retrieved_doc or []:
        entry = sources_by_pid.get(str(pid))
        if not entry:
            continue
        key = entry.get("url") or entry.get("title") or str(pid)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        resolved.append(entry)
    return resolved


@router.get("/sessions/{session_id}/messages")
async def get_session_messages(
    session_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
) -> dict[str, object]:
    async with get_session() as db:
        chat_session = await get_chat_session(db, session_id, current_user.id)
        if chat_session is None:
            raise HTTPException(status_code=404, detail="Chat session not found")
        rows = await get_chat_history(db, chat_session.id)
        all_pids = [pid for row in rows for pid in (row.retrieved_doc or [])]
        sources_by_pid = await get_sources_for_passage_ids(db, all_pids) if all_pids else {}
        return {
            **_serialize_session(chat_session),
            "messages": [
                {
                    "id": str(row.id),
                    "role": row.role,
                    "content": row.content,
                    "retrieved_doc": row.retrieved_doc or [],
                    "sources": _resolve_message_sources(row.retrieved_doc, sources_by_pid),
                    "latency_ms": row.latency_ms,
                    "trace_id": row.trace_id,
                    "created_at": row.created_at.isoformat(),
                }
                for row in rows
            ],
        }


@router.delete("/sessions/{session_id}")
async def remove_session(
    session_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
) -> dict[str, object]:
    async with get_session() as db:
        deleted = await delete_chat_session(db, session_id, current_user.id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Chat session not found")
        await db.commit()
    return {"deleted": True, "session_id": str(session_id)}


@router.post("")
async def chat(
    request: ChatRequest,
    current_user: User = Depends(get_current_user),
):
    async with get_session() as db:
        if request.session_id is None:
            session_title = _derive_session_title(request.message)
            chat_session = await create_chat_session(db, current_user.id, title=session_title)
            chat_session_id = chat_session.id
        else:
            chat_session = await get_chat_session(db, request.session_id, current_user.id)
            if chat_session is None:
                raise HTTPException(status_code=404, detail="Chat session not found")
            chat_session_id = chat_session.id
            session_title = chat_session.title

        prior_rows = await get_chat_history(db, chat_session_id)
        if not prior_rows and session_title == "New chat":
            session_title = _derive_session_title(request.message)
            await update_chat_session_title(db, chat_session_id, current_user.id, session_title)
        else:
            await touch_chat_session(db, chat_session_id, current_user.id)

        await add_chat_message(
            db,
            chat_session_id=chat_session_id,
            role="user",
            content=request.message,
            retrieved_doc=None,
        )
        await db.commit()

        history = await prepare_llm_history(
            db,
            chat_session=chat_session,
            prior_rows=prior_rows,
            current_message=request.message,
            system_prompt=SYSTEM_PROMPT,
        )

    user_id_str = str(current_user.id)
    session_id_str = str(chat_session_id)

    async def stream_response():
        started = time.perf_counter()
        final_answer = ""
        retrieved_ids: list[str] | None = None
        had_error = False
        trace_id: str | None = None
        latency_ms: float | None = None
        ttft_ms: float | None = None
        agent_steps = 1
        tool_calls_count = 0

        yield (
            f"data: {json.dumps({'type': 'session', 'session_id': session_id_str, 'user_id': user_id_str, 'title': session_title}, ensure_ascii=False)}\n\n"
        )

        with propagate_trace_context(
            user_id=user_id_str,
            session_id=session_id_str,
            trace_name="chat-turn",
            metadata={"username": current_user.username, "session_title": session_title},
        ):
            with observe_span(
                "chat-turn",
                as_type="span",
                input={"message": request.message, "history_turns": len(history)},
                metadata={"user_id": user_id_str, "session_id": session_id_str},
                as_root=True,
            ) as root_obs:
                trace_id = current_trace_id()
                logger.info(
                    "Chat stream started | user_id={} | session_id={} | trace_id={} | history_turns={}",
                    user_id_str,
                    session_id_str,
                    trace_id,
                    len(history),
                )
                try:
                    async for event in run_agent_stream(
                        history,
                        current_message=request.message,
                        user_id=current_user.id,
                    ):
                        if event["type"] == "sources":
                            yield f"data: {json.dumps({'type': 'sources', 'sources': event['sources']}, ensure_ascii=False)}\n\n"
                        elif event["type"] == "token":
                            if ttft_ms is None:
                                ttft_ms = round((time.perf_counter() - started) * 1000, 2)
                            yield f"data: {json.dumps({'type': 'token', 'content': event['content']}, ensure_ascii=False)}\n\n"
                        elif event["type"] == "done":
                            final_answer = event.get("answer") or ""
                            retrieved_ids = event.get("retrieved_ids")
                            agent_steps = int(event.get("steps") or 1)
                            tool_calls_count = int(event.get("tool_calls_count") or 0)
                except httpx.HTTPStatusError as e:
                    had_error = True
                    logger.exception("Provider HTTP error in chat stream")
                    error_message = f"Provider error: {e.response.status_code} - {e.response.text}"
                    root_obs.update(level="ERROR", status_message=error_message)
                    yield f"data: {json.dumps({'type': 'error', 'content': error_message}, ensure_ascii=False)}\n\n"
                except Exception as e:
                    had_error = True
                    logger.exception("Unhandled error in chat stream")
                    error_message = f"Internal error: {str(e)}"
                    root_obs.update(level="ERROR", status_message=error_message)
                    yield f"data: {json.dumps({'type': 'error', 'content': error_message}, ensure_ascii=False)}\n\n"

                if not had_error and final_answer:
                    latency_ms = round((time.perf_counter() - started) * 1000, 2)
                    has_citations = 1 if re.search(r"\[[^\]]+\]\(https?://", final_answer) else 0
                    logger.info(
                        "Chat stream completed | user_id={} | session_id={} | trace_id={} | latency_ms={} | ttft_ms={} | steps={} | tool_calls={} | retrieved={} | has_citations={}",
                        user_id_str,
                        session_id_str,
                        trace_id,
                        latency_ms,
                        ttft_ms,
                        agent_steps,
                        tool_calls_count,
                        len(retrieved_ids or []),
                        has_citations,
                    )
                    root_obs.update(
                        output={
                            "answer": final_answer,
                            "retrieved_ids": retrieved_ids,
                            "latency_ms": latency_ms,
                            "ttft_ms": ttft_ms,
                            "steps": agent_steps,
                            "tool_calls_count": tool_calls_count,
                        }
                    )
                    score_trace(
                        trace_id=trace_id,
                        name="latency_ms",
                        value=latency_ms,
                        data_type="NUMERIC",
                    )
                    if ttft_ms is not None:
                        score_trace(
                            trace_id=trace_id,
                            name="ttft_ms",
                            value=ttft_ms,
                            data_type="NUMERIC",
                        )
                    score_trace(
                        trace_id=trace_id,
                        name="agent_steps",
                        value=agent_steps,
                        data_type="NUMERIC",
                    )
                    score_trace(
                        trace_id=trace_id,
                        name="tool_calls_count",
                        value=tool_calls_count,
                        data_type="NUMERIC",
                    )
                    score_trace(
                        trace_id=trace_id,
                        name="retrieved_passage_count",
                        value=len(retrieved_ids or []),
                        data_type="NUMERIC",
                    )
                    score_trace(
                        trace_id=trace_id,
                        name="has_citations",
                        value=has_citations,
                        data_type="BOOLEAN",
                    )
                    async with get_session() as db:
                        await add_chat_message(
                            db,
                            chat_session_id=chat_session_id,
                            role="assistant",
                            content=final_answer,
                            retrieved_doc=retrieved_ids,
                            latency_ms=latency_ms,
                            trace_id=trace_id,
                        )
                        await touch_chat_session(db, chat_session_id, current_user.id)
                        await db.commit()

                flush_langfuse()

        yield f"data: {json.dumps({'type': 'done', 'trace_id': trace_id, 'latency_ms': latency_ms}, ensure_ascii=False)}\n\n"

    return StreamingResponse(stream_response(), media_type="text/event-stream")
