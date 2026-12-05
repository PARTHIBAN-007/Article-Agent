from contextlib import asynccontextmanager
import asyncio
import sys
import uuid

import inngest
import inngest.fast_api
import jwt
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from loguru import logger
from loguru import logger

from src.api import auth, chat, publications
from src.auth.security import decode_access_token
from src.config import get_settings
from src.db.queries import get_user_by_id
from src.db.session import close_engine, get_session, init_engine
from src.inngest import inngest_client
from src.ingestion.backfill import insert_publication
from src.ingestion.ingest import ingest_article
from src.mcp_server import mcp
from src.mcp_server.publications import current_user_id
from src.observability import (
    check_langfuse_health,
    ensure_default_prompt,
    init_langfuse,
    shutdown_langfuse,
)
from src.services.agent import SYSTEM_PROMPT

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting Article Agent API")
    init_engine()
    if init_langfuse() is not None:
        settings = get_settings()
        ensure_default_prompt(
            name=settings.langfuse_prompt_name,
            prompt_text=SYSTEM_PROMPT,
            label=settings.langfuse_prompt_label,
        )
    async with mcp.session_manager.run():
        logger.info("Article Agent API ready")
        yield
    logger.info("Shutting down Article Agent API")
    shutdown_langfuse()
    await close_engine()


app = FastAPI(
    title="Article Agent API",
    description="API for the Article Agent application.",
    version="1.0.0",
    lifespan=lifespan,
)

inngest.fast_api.serve(
    app,
    functions=[ingest_article, insert_publication],
    client=inngest_client,
)

class _MCPAuthMiddleware:
    """Require a valid Bearer JWT on /mcp requests and bind current_user_id."""

    def __init__(self, app_asgi) -> None:
        self.app_asgi = app_asgi

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app_asgi(scope, receive, send)
            return

        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        auth_header = headers.get(b"authorization", b"").decode("latin-1")
        if not auth_header.lower().startswith("bearer "):
            resp = JSONResponse({"detail": "Not authenticated"}, status_code=401, headers={"WWW-Authenticate": "Bearer"})
            await resp(scope, receive, send)
            return

        token_str = auth_header[7:].strip()
        try:
            payload = decode_access_token(token_str)
            user_id = uuid.UUID(str(payload.get("sub")))
        except (jwt.InvalidTokenError, ValueError, TypeError):
            resp = JSONResponse({"detail": "Invalid or expired authentication token"}, status_code=401, headers={"WWW-Authenticate": "Bearer"})
            await resp(scope, receive, send)
            return

        async with get_session() as db:
            user = await get_user_by_id(db, user_id)
        if user is None or not user.is_active:
            resp = JSONResponse({"detail": "User account not found or inactive"}, status_code=401, headers={"WWW-Authenticate": "Bearer"})
            await resp(scope, receive, send)
            return

        ctx_token = current_user_id.set(user.id)
        try:
            await self.app_asgi(scope, receive, send)
        finally:
            current_user_id.reset(ctx_token)


app.mount("/mcp", _MCPAuthMiddleware(mcp.streamable_http_app(streamable_http_path="/", stateless_http=True)))

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
app.include_router(chat.router, prefix="/api/chat", tags=["chat"])
app.include_router(publications.router, prefix="/api/publications", tags=["publications"])


@app.get("/health", tags=["health"])
async def health() -> dict[str, object]:
    return {
        "status": "ok",
        "langfuse": check_langfuse_health(),
    }


