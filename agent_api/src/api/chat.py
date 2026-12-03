import json
import time
import uuid

import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from loguru import logger
from pydantic import BaseModel, Field

from src.db.queries import (
    add_chat_message,
    create_chat_session,
    get_chat_history,
    get_chat_session,
)
from src.db.session import get_session
from src.services.agent import run_agent_stream

router = APIRouter()
RANDOM_BROWSER_USER = "browser-user"


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    session_id: uuid.UUID | None = None


class SessionRequest(BaseModel):
    user_id: str = Field(default=RANDOM_BROWSER_USER, min_length=1)


@router.post("/session")
async def create_session(payload: SessionRequest) -> dict:
    async with get_session() as db:
        chat_session = await create_chat_session(db, payload.user_id)
        await db.commit()
        return {"session_id": str(chat_session.id), "user_id": chat_session.user_id}


@router.post("")
async def chat(request: ChatRequest):
    async with get_session() as db:
        if request.session_id is None:
            chat_session = await create_chat_session(db, RANDOM_BROWSER_USER)
            await db.commit()
            chat_session_id = chat_session.id
        else:
            chat_session = await get_chat_session(db, request.session_id, RANDOM_BROWSER_USER)
            if chat_session is None:
                raise HTTPException(status_code=404, detail="Chat session not found")
            chat_session_id = chat_session.id

        await add_chat_message(
            db,
            chat_session_id=chat_session_id,
            role="user",
            content=request.message,
            retrieved_doc=None,
        )
        await db.commit()

        history_rows = await get_chat_history(db, chat_session_id)
        history = [
            {"role": row.role, "content": row.content}
            for row in history_rows[:-1]
            if row.role in {"user", "assistant"}
        ]

    async def stream_response():
        started = time.perf_counter()
        final_answer = ""
        retrieved_ids: list[str] | None = None
        had_error = False

        yield f"data: {json.dumps({'type': 'session', 'session_id': str(chat_session_id)}, ensure_ascii=False)}\n\n"

        try:
            async for event in run_agent_stream(history, current_message=request.message):
                if event["type"] == "sources":
                    yield f"data: {json.dumps({'type': 'sources', 'sources': event['sources']}, ensure_ascii=False)}\n\n"
                elif event["type"] == "token":
                    yield f"data: {json.dumps({'type': 'token', 'content': event['content']}, ensure_ascii=False)}\n\n"
                elif event["type"] == "done":
                    final_answer = event.get("answer") or ""
                    retrieved_ids = event.get("retrieved_ids")
        except httpx.HTTPStatusError as e:
            had_error = True
            logger.exception("Provider HTTP error in chat stream")
            error_message = f"Provider error: {e.response.status_code} - {e.response.text}"
            yield f"data: {json.dumps({'type': 'error', 'content': error_message}, ensure_ascii=False)}\n\n"
        except Exception as e:
            had_error = True
            logger.exception("Unhandled error in chat stream")
            error_message = f"Internal error: {str(e)}"
            yield f"data: {json.dumps({'type': 'error', 'content': error_message}, ensure_ascii=False)}\n\n"

        if not had_error and final_answer:
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            async with get_session() as db:
                await add_chat_message(
                    db,
                    chat_session_id=chat_session_id,
                    role="assistant",
                    content=final_answer,
                    retrieved_doc=retrieved_ids,
                    latency_ms=latency_ms,
                )
                await db.commit()

        yield "data: {\"type\": \"done\"}\n\n"

    return StreamingResponse(stream_response(), media_type="text/event-stream")
