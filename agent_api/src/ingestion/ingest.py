from __future__ import annotations

from datetime import datetime , timedelta
from loguru import logger
import inngest
from src.config import get_settings
settings =get_settings()

from src.inngest import inngest_client



from typing import Literal, cast


from src.services.chunking import chunk_text
from src.services.embeddings import embed_text
from src.services.fetcher import fetch_article
from src.services.parser import parse_html

from src.db.session import get_session
from src.db.queries import upsert_article , get_article_by_canonical_id, insert_passages , upsert_passages , invalidate_passages


from src.inngest import ARTICLE_DISCOVERED, ARTICLE_INGESTED, ARTICLE_UPDATED, ArticleDiscovered, ArticleIngested, ArticleUpdated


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
    logger.info("Ingestion started | canonical_id={} | publication_id={} | url={}", payload.canonical_id, payload.publication_id, payload.url)

    async def _fetch_html() -> dict[str,object]:
        logger.info("Fetching article | url={}", payload.url)
        page = await fetch_article(payload.url)
        logger.success("Article fetched | url={} | bytes={}", page.url, len(page.html))
        return page.model_dump(mode = "json")

    pages = await ctx.step.run("fetch-html", _fetch_html)

    async def _parse() -> dict[str,object]:
        logger.info("Parsing article HTML | url={}", pages["url"])
        article = parse_html(str(pages["html"]), str(pages["url"]), fallback_published_at=payload.published_at)
        logger.success("Article parsed | title={} | text_length={}", article.title, len(article.text))
        return article.model_dump(mode="json")

    parsed = await ctx.step.run("parse", _parse)

    async def _check_content_change() -> dict[str, object]:
        async with get_session() as session:
            existing = await get_article_by_canonical_id(session, payload.canonical_id, user_id=payload.user_id)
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
    if not change_info["changed"]:
        logger.info("Article content unchanged, skipping | canonical_id={}", payload.canonical_id)
        return {"article_id": str(change_info["article_id"]), "status": "unchanged", "passages": 0}
    is_update = not bool(change_info["is_new"])

    async def _chunk() -> list[str]:
        article_text = str(parsed["text"])
        logger.info("Chunking article | canonical_id={} | text_length={}", payload.canonical_id, len(article_text))
        chunks = chunk_text(
            article_text,
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap_size,
            title=str(parsed["title"]),
            min_chunk_size=settings.min_chunk_size,
        )
        logger.success("Article chunked | canonical_id={} | chunk_count={}", payload.canonical_id, len(chunks))
        return chunks

    chunks = await ctx.step.run("chunk", _chunk)

    async def _embed() -> dict[str,object]:
        logger.info("Generating embeddings | canonical_id={} | chunk_count={}", payload.canonical_id, len(chunks))
        try:
            result = await embed_text(chunks)
            embeddings = result["embeddings"]
            logger.success("Embeddings generated | canonical_id={} | embedding_count={}", payload.canonical_id, len(embeddings))
            return result
        except Exception as error:
            logger.exception("Embedding failed | canonical_id={}", payload.canonical_id)
            raise

    embed_result = await ctx.step.run("embed", _embed)

    async def _persist() -> dict[str,object]:
        logger.info("Persisting article | canonical_id={} | is_update={}", payload.canonical_id, is_update)
        try:
            embeddings = cast("list[list[float]]", embed_result["embeddings"])
            async with get_session() as session:
                article_id = await upsert_article(
                    session, 
                    user_id = payload.user_id,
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
                logger.success("Article persisted | article_id={} | passage_count={} | is_update={}", article_id, passage_count, is_update)
                return {"article_id": str(article_id), "passage_count": passage_count}
        except Exception as error:
            logger.exception("Persistence failed | canonical_id={}", payload.canonical_id)
            raise

    persisted = await ctx.step.run("persist", _persist)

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

    logger.info("Ingestion completed | canonical_id={} | article_id={} | is_update={}", payload.canonical_id, persisted["article_id"], is_update)
    return persisted