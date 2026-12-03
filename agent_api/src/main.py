from contextlib import asynccontextmanager
import asyncio
import sys

import inngest
import inngest.fast_api
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api import chat, publications
from src.db.session import close_engine, init_engine
from src.inngest import inngest_client
from src.ingestion.backfill import insert_publication
from src.ingestion.ingest import ingest_article
from src.mcp_server import mcp

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_engine()
    async with mcp.session_manager.run():
        yield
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

app.mount("/mcp", mcp.streamable_http_app(streamable_http_path="/", stateless_http=True))

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chat.router, prefix="/api/chat", tags=["chat"])
app.include_router(publications.router, prefix="/api/publications", tags=["publications"])


