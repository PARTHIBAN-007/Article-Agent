from __future__ import annotations

from typing import Any

import inngest
from mcp.server import MCPServer

from src.db.queries import list_articles as query_list_articles
from src.db.queries import list_publications as query_list_publications
from src.db.session import get_session
from src.inngest import PUBLICATION_ADDED, PublicationAdded, inngest_client
from src.retrieval.hybrid import search as hybrid_search

mcp = MCPServer("ArticleAgentPublications")


@mcp.tool()
async def list_publications(limit: int = 20) -> list[dict[str, Any]]:
    """List all publications currently stored in the library."""
    bounded_limit = max(1, min(limit, 100))
    async with get_session() as session:
        rows = await query_list_publications(session)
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
    """List stored articles, optionally filtered by a topic or keyword."""
    async with get_session() as session:
        return await query_list_articles(session, topic=topic, limit=limit)


@mcp.tool()
async def search_knowledge(query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Search stored article passages using hybrid retrieval to ground answers in library content."""
    bounded_limit = max(1, min(limit, 10))
    async with get_session() as session:
        results = await hybrid_search(session, query, limit=bounded_limit)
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
    cleaned_url = feed_url.strip()
    if not cleaned_url:
        return {"status": "error", "detail": "feed_url must not be empty"}

    payload = PublicationAdded(
        name=name.strip() or cleaned_url,
        slug=(slug.strip() if slug else None),
        feed_url=cleaned_url,
    )
    event = inngest.Event(
        name=PUBLICATION_ADDED,
        data=payload.model_dump(mode="json"),
    )
    try:
        event_ids = await inngest_client.send(event)
    except Exception as exc:
        return {
            "status": "error",
            "detail": f"Could not dispatch ingestion event to Inngest: {exc}",
        }
    return {
        "status": "started",
        "event_id": event_ids[0] if event_ids else None,
        "feed_url": cleaned_url,
    }
