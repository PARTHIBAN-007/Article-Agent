from __future__ import annotations

import re
import uuid
from datetime import datetime

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import (
    Article,
    ChatMessage,
    ChatSession,
    Publication,
    Passage
)

def _normalize_publication_slug(slug: str | list[str]) -> list[str]:
    """Store a single slug or a list of publication aliases consistently."""
    slugs = [slug] if isinstance(slug, str) else slug
    normalized = [value.strip() for value in slugs if value and value.strip()]
    if not normalized:
        raise ValueError("slug must contain at least one non-empty value")
    return normalized


async def insert_publication(
    session: AsyncSession,
    *,
    slug: str | list[str],
    name: str,
    feed_url: str | None = None,
) -> uuid.UUID:
    """Insert a publication and return its id."""
    if not name.strip():
        raise ValueError("name must not be empty")

    publication_id = uuid.uuid4()
    stmt = (
        insert(Publication)
        .values(
            id=publication_id,
            slug=_normalize_publication_slug(slug),
            name=name,
            feed_url=feed_url,
        )
        .returning(Publication.id)
    )
    return (await session.execute(stmt)).scalar_one()


async def upsert_publication(
    session: AsyncSession,
    *,
    slug: str | list[str],
    name: str,
    feed_url: str | None = None,
    homepage: str | None = None,
) -> uuid.UUID:
    """Insert or update a publication without requiring a slug unique constraint."""
    del homepage  # The current publication model does not expose a homepage column.

    normalized = _normalize_publication_slug(slug)
    existing = await get_publication_by_feed_url(session, feed_url) if feed_url else None
    if existing is None:
        existing = await get_publication_by_slug(session, normalized)
    if existing is None:
        return await insert_publication(
            session,
            slug=normalized,
            name=name,
            feed_url=feed_url,
        )

    existing.name = name
    existing.feed_url = feed_url
    existing.slug = normalized
    await session.flush()
    return existing.id

async def get_publication_by_slug(
    session: AsyncSession,
    slug: str | list[str],
) -> Publication | None:
    normalized = _normalize_publication_slug(slug)
    stmt = select(Publication).where(Publication.slug.contains(normalized))
    return (await session.execute(stmt)).scalar_one_or_none()

async def get_publication_by_feed_url(
    session: AsyncSession,
    feed_url: str,
) -> Publication | None:
    normalized = feed_url.strip()
    if not normalized:
        return None
    stmt = select(Publication).where(Publication.feed_url == normalized)
    return (await session.execute(stmt)).scalar_one_or_none()

async def get_existing_canonical_ids(session: AsyncSession, canonical_ids: list[str]) -> set[str]:
    stmt = select(Article.canonical_id).where(Article.canonical_id.in_(canonical_ids))
    return set((await session.execute(stmt)).scalars())

async def list_publications(session: AsyncSession) -> list[Publication]:
    stmt = select(Publication)
    return list((await session.execute(stmt)).scalars())


async def list_articles(
    session: AsyncSession,
    *,
    topic: str | None = None,
    limit: int = 20,
) -> list[dict[str, object]]:
    """List stored articles, optionally filtered by topic/keyword across title and text."""
    bounded_limit = max(1, min(limit, 50))
    stmt = (
        select(
            Article.id,
            Article.title,
            Article.url,
            Article.author,
            Article.published_at,
            Publication.name.label("publication_name"),
        )
        .join(Publication, Publication.id == Article.publication_id)
        .order_by(Article.published_at.desc())
        .limit(bounded_limit)
    )
    cleaned_topic = (topic or "").strip()
    if cleaned_topic:
        pattern = f"%{cleaned_topic}%"
        tsquery = func.websearch_to_tsquery("english", cleaned_topic)
        document = func.to_tsvector("english", Article.title).op("||")(
            func.to_tsvector("english", Article.text)
        )
        stmt = stmt.where(
            or_(
                Article.title.ilike(pattern),
                Article.text.ilike(pattern),
                document.op("@@")(tsquery),
            )
        )

    rows = (await session.execute(stmt)).all()
    return [
        {
            "article_id": str(row.id),
            "title": row.title,
            "url": row.url,
            "author": row.author,
            "published_at": row.published_at.isoformat(),
            "publication_name": row.publication_name,
        }
        for row in rows
    ]

async def upsert_article(
        session: AsyncSession,
        *,
        canonical_id: str,
        publication_id: uuid.UUID,
        url: str,
        title: str,
        author: str | None,
        published_at: datetime,
        content_hash: str, 
        text: str,
) -> uuid.UUID:
    stmt = (
        insert(Article)
        .values(
            id = uuid.uuid4(),
            canonical_id = canonical_id,
            publication_id = publication_id,
            url = url,
            title = title,
            author = author,
            published_at = published_at,
            content_hash = content_hash,
            text = text,
        )
        .on_conflict_do_update(
            index_elements= [Article.canonical_id],
            set_ = {
                "title": title,
                "author": author,
                "published_at": published_at,
                "content_hash": content_hash,
                "text": text,
                "updated_at": func.now()
            }
        )
        .returning(Article.id)
    )

    return (await session.execute(stmt)).scalar_one()


async def get_article_by_canonical_id(session: AsyncSession, canonical_id: str) -> Article | None:
    stmt = select(Article).where(Article.canonical_id == canonical_id)
    return (await session.execute(stmt)).scalar_one_or_none()


async def insert_passages(
    session: AsyncSession,
    *,
    article_id: uuid.UUID,
    passages: list[dict[str, object]],
) -> int:
    """Insert new passage rows for an article."""
    if not passages:
        return 0

    rows = [
        {
            "id": uuid.uuid4(),
            "article_id": article_id,
            "chunk_index": p["chunk_index"],
            "text": p["text"],
            "embedding": p["embedding"],
            "tsv": func.to_tsvector("english", str(p["text"])),
        }
        for p in passages
    ]
    await session.execute(insert(Passage).values(rows))
    return len(rows)



async def upsert_passages(
    session: AsyncSession,
    *,
    article_id: uuid.UUID,
    passages: list[dict[str, object]],
) -> int:
    """Insert new passages or update existing ones on (article_id, chunk_index) conflict."""
    if not passages:
        return 0

    rows = [
        {
            "id": uuid.uuid4(),
            "article_id": article_id,
            "chunk_index": p["chunk_index"],
            "text": p["text"],
            "embedding": p["embedding"],
            "tsv": func.to_tsvector("english", str(p["text"])),
        }
        for p in passages
    ]
    stmt = insert(Passage).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=[Passage.article_id, Passage.chunk_index],
        set_={
            "text": stmt.excluded.text,
            "embedding": stmt.excluded.embedding,
            "tsv": stmt.excluded.tsv,
        },
    )
    await session.execute(stmt)
    return len(rows)


async def invalidate_passages(session: AsyncSession, article_id: uuid.UUID) -> int:
    """Mark currently active passages for an article as invalid by setting valid_to."""
    stmt = (
        update(Passage)
        .where(
            Passage.article_id == article_id,
            Passage.valid_to.is_(None),
        )
        .values(valid_to=func.now())
    )
    result = await session.execute(stmt)
    rowcount = getattr(result, "rowcount", 0)
    return rowcount if isinstance(rowcount, int) and rowcount >= 0 else 0


_BM25_FILLER_WORDS = {
    "a", "an", "and", "are", "about", "according", "article", "articles",
    "can", "claim", "claims", "could", "detail", "details", "do", "does",
    "explain", "find", "for", "from", "give", "how", "in", "is", "it",
    "latest", "list", "me", "my", "of", "on", "or", "paper", "papers",
    "publication", "publications", "published", "recent", "report", "reports",
    "say", "says", "search", "show", "stories", "story", "summarize", "summary",
    "tell", "that", "the", "their", "this", "to", "topic", "topics", "what",
    "which", "who", "with", "you", "your",
}


def _build_or_tsquery_text(query: str) -> str:
    tokens = [t.lower() for t in re.findall(r"[A-Za-z0-9]+", query)]
    keywords = [t for t in tokens if t not in _BM25_FILLER_WORDS]
    chosen = keywords or tokens
    seen: set[str] = set()
    unique = [t for t in chosen if not (t in seen or seen.add(t))]
    return " | ".join(unique)


async def search_passages_bm25(
        session: AsyncSession, query: str, limit: int
) -> list[dict[str,object]]:
    document = func.to_tsvector("english", Article.title).op("||")(
        func.coalesce(Passage.tsv, func.to_tsvector("english", Passage.text))
    )

    async def _run(tsquery) -> list:
        rank = func.ts_rank(document, tsquery)
        stmt = (
            select(
                Passage.id,
                Passage.text,
                Article.title,
                Article.author,
                Article.url,
                Article.published_at,
                rank.label("rank"),
            )
            .join(Article, Article.id == Passage.article_id)
            .where(document.op("@@")(tsquery), Passage.valid_to.is_(None))
            .order_by(rank.desc())
            .limit(limit)
        )
        return (await session.execute(stmt)).all()

    rows = await _run(func.websearch_to_tsquery("english", query))
    if not rows:
        or_query = _build_or_tsquery_text(query)
        if or_query:
            rows = await _run(func.to_tsquery("english", or_query))

    return [
        {
            "passage_id": str(row.id),
            "text": row.text,
            "title": row.title,
            "author": row.author,
            "url": row.url,
            "published_at": row.published_at.isoformat(),
            "rank": float(row.rank),
        }
        for row in rows
    ]

async def search_passags_dense(
        session: AsyncSession , query_embedding: list[float], limit: int
) -> list[dict[str,object]]:
    stmt = (
        select(
            Passage.id,
            Passage.text,
            Passage.embedding,
            Article.title,
            Article.author,
            Article.url,
            Article.published_at,
        )
        .join(Article, Article.id == Passage.article_id)
        .where(Passage.valid_to.is_(None), Passage.embedding.is_not(None))
        .limit(max(limit * 10, 100))
    )

    rows = (await session.execute(stmt)).all()

    query_norm = sum(value * value for value in query_embedding) ** 0.5
    ranked: list[dict[str, object]] = []
    for row in rows:
        embedding = list(row.embedding or [])
        if len(embedding) != len(query_embedding):
            continue
        vector_norm = sum(value * value for value in embedding) ** 0.5
        if query_norm == 0.0 or vector_norm == 0.0:
            similarity = 0.0
        else:
            similarity = sum(a * b for a, b in zip(query_embedding, embedding)) / (query_norm * vector_norm)
        ranked.append({
            "passage_id": str(row.id),
            "text": row.text,
            "title": row.title,
            "author": row.author,
            "url": row.url,
            "published_at": row.published_at.isoformat(),
            "rank": similarity,
        })

    ranked.sort(key=lambda item: -float(item["rank"]))
    return ranked[:limit]

async def create_chat_session(session: AsyncSession, user_id: str) -> ChatSession:
    chat_session = ChatSession(user_id=user_id)
    session.add(chat_session)
    await session.flush()
    return chat_session


async def get_chat_session(
    session: AsyncSession,
    session_id: uuid.UUID,
    user_id: str,
) -> ChatSession | None:
    stmt = select(ChatSession).where(
        ChatSession.id == session_id,
        ChatSession.user_id == user_id,
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def get_chat_history(
    session: AsyncSession,
    chat_session_id: uuid.UUID,
) -> list[ChatMessage]:
    stmt = (
        select(ChatMessage)
        .where(ChatMessage.session_id == chat_session_id)
        .order_by(ChatMessage.created_at.asc(), ChatMessage.id.asc())
    )
    return list((await session.execute(stmt)).scalars())


async def add_chat_message(
    session: AsyncSession,
    *,
    chat_session_id: uuid.UUID,
    role: str,
    content: str,
    retrieved_doc: list[str] | None = None,
    latency_ms: float | None = None,
) -> ChatMessage:
    message = ChatMessage(
        session_id=chat_session_id,
        role=role,
        content=content,
        retrieved_doc=retrieved_doc,
        latency_ms=latency_ms,
    )
    session.add(message)
    await session.flush()
    return message