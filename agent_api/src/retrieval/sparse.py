from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.db.queries import search_passages_bm25


async def search(
    session: AsyncSession,
    query: str,
    limit: int,
    *,
    user_id: uuid.UUID | None = None,
) -> list[dict[str, object]]:
    return await search_passages_bm25(session, query, limit, user_id=user_id)