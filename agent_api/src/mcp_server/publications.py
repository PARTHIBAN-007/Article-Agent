from __future__ import annotations

from contextvars import ContextVar
from typing import Any
import uuid

import inngest
from loguru import logger
from mcp.server import MCPServer

from src.db.queries import list_articles as query_list_articles
from src.db.queries import list_publications as query_list_publications
from src.db.session import get_session
from src.inngest import PUBLICATION_ADDED, PublicationAdded, inngest_client
from src.retrieval.hybrid import search as hybrid_search

mcp = MCPServer("ArticleAgentPublications")
current_user_id: ContextVar[uuid.UUID | None] = ContextVar("mcp_current_user_id", default=None)


def _require_user_id() -> uuid.UUID:
    user_id = current_user_id.get()
    if user_id is None:
        raise PermissionError("Authentication required for MCP tools")
    return user_id


@mcp.tool()
async def list_publications(limit: int = 20) -> list[dict[str, Any]]:
    """List all publications currently stored for the active account."""
    user_id = _require_user_id()
    bounded_limit = max(1, min(limit, 100))
    async with get_session() as session:
        rows = await query_list_publications(session, user_id=user_id)
        return [
            {
                "id": str(row.id),
                "name": row.name,
                "slug": row.slug,
                "feed_url": row.feed_url,
            }
            for row in rows[:bounded_limit]
        ]


@mcp.tool()
async def list_articles(topic: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
    """List stored articles for the active account, optionally filtered by a topic or keyword."""
    user_id = _require_user_id()
    async with get_session() as session:
        return await query_list_articles(session, topic=topic, limit=limit, user_id=user_id)


@mcp.tool()
async def search_knowledge(query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Search stored article passages for the active account using hybrid retrieval."""
    user_id = _require_user_id()
    bounded_limit = max(1, min(limit, 10))
    async with get_session() as session:
        results = await hybrid_search(session, query, limit=bounded_limit, user_id=user_id)
    logger.info("MCP search_knowledge | query={!r} | hits={}", query, len(results))
    return [
        {
            "passage_id": str(item["passage_id"]),
            "title": str(item["title"]),
            "url": str(item["url"]),
            "author": item.get("author"),
            "published_at": str(item["published_at"]),
            "text": str(item["text"]),
        }
        for item in results
    ]


@mcp.tool()
async def add_publication(name: str, feed_url: str, slug: str | None = None) -> dict[str, Any]:
    """Queue a new publication RSS/Atom feed for background ingestion via Inngest."""
    user_id = _require_user_id()
    cleaned_url = feed_url.strip()
    if not cleaned_url:
        return {"status": "error", "detail": "feed_url must not be empty"}

    payload = PublicationAdded(
        name=name.strip() or cleaned_url,
        slug=(slug.strip() if slug else None),
        feed_url=cleaned_url,
        user_id=user_id,
    )
    event = inngest.Event(
        name=PUBLICATION_ADDED,
        data=payload.model_dump(mode="json"),
    )
    try:
        event_ids = await inngest_client.send(event)
    except Exception as exc:
        logger.exception("MCP add_publication failed | feed_url={}", cleaned_url)
        return {
            "status": "error",
            "detail": f"Could not dispatch ingestion event to Inngest: {exc}",
        }
    logger.info("MCP add_publication queued | feed_url={} | event_id={}", cleaned_url, event_ids[0] if event_ids else None)
    return {
        "status": "started",
        "event_id": event_ids[0] if event_ids else None,
        "feed_url": cleaned_url,
    }
