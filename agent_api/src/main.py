from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware


from src.api import chat, publications
from src.db.session import init_engine, close_engine

async def lifespan(app: FastAPI):
    init_engine()
    yield
    await close_engine()

app = FastAPI(
    title = "Article Agent API",
    description = "API for the Article Agent application.",
    version = "1.0.0",
    lifespan = lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chat.router, prefix="/api/chat", tags=["chat"])
app.include_router(publications.router, prefix="/api/publications", tags=["publications"])


