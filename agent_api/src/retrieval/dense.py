from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from src.db.queries import search_passags_dense
from src.services.embeddings import embed_text

async def search(session: AsyncSession, query: str, limit: int) -> list[dict[str,object]]:
    query_embeddings = await embed_text([query])
    (query_embedding, ) = query_embeddings["embeddings"]
    return await search_passags_dense(session, query_embedding, limit)