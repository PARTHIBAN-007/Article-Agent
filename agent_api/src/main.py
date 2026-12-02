from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware


from src.api import chat, publications
import inngest.fast_api
from src.db.session import init_engine, close_engine
import asyncio
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
async def lifespan(app: FastAPI):
    await init_engine()
    yield
    await close_engine()

from src.inngest import inngest_client
from src.ingestion.ingest import ingest_article
from src.ingestion.backfill import insert_publication
import inngest

functions = [ingest_article, insert_publication]


app = FastAPI(
    title = "Article Agent API",
    description = "API for the Article Agent application.",
    version = "1.0.0",
    lifespan = lifespan
)
inngest.fast_api.serve(app, functions=functions, client=inngest_client)



app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chat.router, prefix="/api/chat", tags=["chat"])
app.include_router(publications.router, prefix="/api/publications", tags=["publications"])


