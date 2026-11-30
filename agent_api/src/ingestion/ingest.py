from __future__ import annotations

from datetime import datetime , timedelta
from loguru import logger
import inngest
from src.config import get_settings
settings =get_settings()

inngest_client = inngest.Inngest(
    app_id= "Article-Agent",
    logger = logger
)

PUBLICATION_ADDED = "publication.added"
ARTICLE_DISCOVERED = "article.discovered"
ARTICLE_INGESTED = "article.ingested"
ARTICLE_UPDATED = "article.updated"

from pydantic import BaseModel
from uuid import UUID
from typing import Literal, cast

DiscoverySource = Literal["rss", "backfill", "manual", "poll"]

from src.services.chunking import chunk_text
from src.services.embeddings import embed_text
from src.services.fetcher import fetch_article
from src.services.parser import parse_html

from src.db.session import get_session
from src.db.queries import upsert_article , get_article_by_canonical_id, insert_passages , upsert_passages , invalidate_passages

class PublicationAdded(BaseModel):
    """FastAPI endpoint -> discovery/backfill. Kicks off ingestion for one publication."""

    feed_url: str
    name: str | None = None


class ArticleDiscovered(BaseModel):
    """discovery/backfill/freshness -> ingest. One candidate article to fetch."""

    canonical_id: str
    publication_id: UUID
    url: str
    title: str
    published_at: datetime
    via: DiscoverySource


class ArticleIngested(BaseModel):
    """ingest -> anyone listening. An article's passages are now persisted."""

    canonical_id: str
    article_id: UUID
    content_hash: str
    passage_count: int


class ArticleUpdated(BaseModel):
    """ingest -> anyone listening. An article's passages were superseded and updated."""

    canonical_id: str
    article_id: UUID
    content_hash: str
    passage_count: int

@inngest_client.create_function(
    fn_id = "ingest-article",
    trigger = inngest.TriggerEvent(event = ARTICLE_DISCOVERED),
    concurrency= [
        inngest.Concurrency(
            key = "event.data.publication_id",
            limit = settings.concurrency_per_publication,
        )
    ],
    throttle = inngest.Throttle(
        limit = settings.ingest_runs_per_minute,
        period = timedelta(minutes = 1),
    ),
    priority= inngest.Priority(
        run = ( 
            f"event.data.via == 'manual' ? {settings.priority_manual_s} "
            f": {settings.priority_backfill_s}"
        )
    ),
    retries= 3,

)
async def ingest_article(ctx: inngest.Context) -> dict[str,object]:
    payload = ArticleDiscovered.model_validate(ctx.event.data)

    async def _fetch_html() -> dict[str,object]:
        page = await fetch_article(payload.url)
        return page.model_dump(mode = "json")

    pages = await ctx.step.run("fetch-html", _fetch_html)

    async def _parse() -> dict[str,object]:
        article = parse_html(str(pages["html"]) , str(pages["url"]) , fallback_published_at=payload.published_at)
        return article.model_dump(mode= "json")

    parsed = await ctx.step.run("parse",_parse)

    async def _check_content_change() -> dict[str, object]:
        async with get_session() as session:
            existing = await get_article_by_canonical_id(session,payload.canonical_id)
            if existing is None:
                return {"is_new": True, "changed": True, "article_id": None}
            if existing.content_hash == str(parsed["content_hash"]):
                return {
                    "is_new": False,
                    "changed": False,
                    "article_id": str(existing.id)
                }
            return {"is_new": False, "changed": True, "article_id": str(existing.id)}

    change_info = await ctx.step.run("check-content-change", _check_content_change)
    is_update = not bool(change_info["is_new"])

    async def _chunk() -> list[str]:
        return chunk_text(
            str("parsed_text"),
            chunk_size= settings.chunk_size,
            chunk_overlap= settings.chunk_overlap_size,
        )

    chunks = await ctx.step.run("chunk", _chunk)

    async def _embed() -> dict[str,object]:
        return await embed_text(chunks)

    embed_result = await ctx.step.run("embed",_embed)

    async def _persist() -> dict[str,object]:
        embeddings = cast("list[list[float]]",embed_result["embeddings"])
        async with get_session() as session:
            article_id = await upsert_article(
                session, 
                canonical_id = payload.canonical_id,
                publication_id = payload.publication_id,
                url = str(pages["url"]),
                title = str(parsed["title"]),
                author= parsed["author"],
                published_at= datetime.fromisoformat(str(parsed["published_at"])),
                content_hash = str(parsed["content_hash"]),
                text = str(parsed["text"]),
            )
            passage_data = [
                {"chunk_index": i , "text": chunk, "embedding": embedding}
                for i, (chunk,embedding) in enumerate(zip(chunks,embeddings,strict = True))
            ]


            if is_update:
                await invalidate_passages(session, article_id=article_id)
                passage_count = await upsert_passages(
                    session,
                    article_id=article_id,
                    passages=passage_data,
                )
            else:
                passage_count = await insert_passages(
                    session,
                    article_id=article_id,
                    passages=passage_data,
                )

            await session.commit()
            return {"article_id": str(article_id), "passage_count": passage_count}

    persisted = await ctx.step.run("persist",_persist)

    async def _emit() -> dict[str, bool]:
        if is_update:
            updated_event = ArticleUpdated(
                canonical_id= payload.canonical_id,
                article_id= persisted["article_id"],
                content_hash= str(parsed["content_hash"]),
                passage_count= persisted["passage_count"],
            )
            await inngest_client.send(
                inngest.Event(name = ARTICLE_UPDATED, data = updated_event.model_dump(mode = "json"))
            )
        else:
            ingested_event = ArticleIngested(
                canonical_id= payload.canonical_id,
                article_id= persisted["article_id"],
                content_hash= str(parsed["content_hash"]),
                passage_count= persisted["passage_count"],
            )
            await inngest_client.send(
                inngest.Event(name = ARTICLE_INGESTED, data= ingested_event.model_dump(mode = "json"))
            )

        return {"event_sent": True}

    await ctx.step.run("emit",_emit)

    return persisted