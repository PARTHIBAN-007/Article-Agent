from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.db.queries import search_passages_dense
from src.services.embeddings import embed_text


async def search(
    session: AsyncSession,
    query: str,
    limit: int,
    *,
    user_id: uuid.UUID | None = None,
) -> list[dict[str, object]]:
    query_embeddings = await embed_text([query])
    (query_embedding,) = query_embeddings["embeddings"]
    return await search_passages_dense(session, query_embedding, limit, user_id=user_id)