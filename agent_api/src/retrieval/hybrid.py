from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass
import time
from typing import Any
import uuid

from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import get_settings
from src.db.queries import search_passages_bm25, search_passages_dense
from src.observability import observe_span
from src.services.embeddings import embed_text

settings = get_settings()


@dataclass
class RetrievedCandidate:
    passage_id: str
    text: str
    title: str
    author: str | None
    url: str
    published_at: str
    rrf_score: float
    sparse_rank: int | None = None
    sparse_score: float | None = None
    dense_rank: int | None = None
    dense_score: float | None = None
    source: str = "bm25"


def _candidate(item: dict[str, Any]) -> RetrievedCandidate:
    return RetrievedCandidate(
        passage_id=str(item["passage_id"]),
        text=str(item["text"]),
        title=str(item["title"]),
        author=item.get("author"),
        url=str(item["url"]),
        published_at=str(item["published_at"]),
        rrf_score=0.0,
    )


def compute_rrf(
    sparse_results: list[dict[str, Any]],
    dense_results: list[dict[str, Any]],
    k: int = 60,
) -> list[RetrievedCandidate]:
    """Fuse ranked lists using standard RRF: score(d) = sum(1 / (k + rank))."""
    candidates: dict[str, RetrievedCandidate] = {}

    for rank, item in enumerate(sparse_results, start=1):
        passage_id = str(item["passage_id"])
        candidate = candidates.setdefault(passage_id, _candidate(item))
        candidate.rrf_score += 1.0 / (k + rank)
        candidate.sparse_rank = rank
        candidate.sparse_score = float(item.get("rank", 0.0))
        candidate.source = "bm25"

    for rank, item in enumerate(dense_results, start=1):
        passage_id = str(item["passage_id"])
        candidate = candidates.setdefault(passage_id, _candidate(item))
        candidate.rrf_score += 1.0 / (k + rank)
        candidate.dense_rank = rank
        candidate.dense_score = float(item.get("rank", 0.0))
        candidate.source = "bm25+vector" if candidate.sparse_rank is not None else "vector"

    return sorted(
        candidates.values(),
        key=lambda candidate: (-candidate.rrf_score, candidate.passage_id),
    )


async def hybrid_search(
    session: AsyncSession,
    query: str,
    limit: int = 5,
    fetch_multiplier: int = 2,
    k: int | None = None,
    user_id: uuid.UUID | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rrf_k = k if k is not None else getattr(settings, "rrf_k", 60)
    candidate_fetch_limit = max(limit * fetch_multiplier, 10)

    with observe_span(
        "hybrid-search",
        as_type="retriever",
        input={"query": query, "limit": limit, "rrf_k": rrf_k},
    ) as retriever_obs:
        started = time.perf_counter()
        with observe_span("bm25-search", as_type="retriever", input={"query": query, "limit": candidate_fetch_limit}) as bm25_obs:
            sparse_results = await search_passages_bm25(session, query, candidate_fetch_limit, user_id=user_id)
            bm25_obs.update(output={"hit_count": len(sparse_results)})

        dense_results: list[dict[str, Any]] = []
        try:
            query_embedding_result = await embed_text([query])
            query_embedding = query_embedding_result["embeddings"][0]
            with observe_span("dense-search", as_type="retriever", input={"limit": candidate_fetch_limit}) as dense_obs:
                dense_results = await search_passages_dense(session, query_embedding, candidate_fetch_limit, user_id=user_id)
                dense_obs.update(output={"hit_count": len(dense_results)})
        except Exception as exc:
            logger.warning("Dense retrieval unavailable; falling back to BM25 only: {}", exc)

        fused = [asdict(candidate) for candidate in compute_rrf(sparse_results, dense_results, k=rrf_k)]
        top = fused[:limit]
        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        logger.info(
            "Hybrid search | query={!r} | sparse_hits={} | dense_hits={} | returned={} | duration_ms={}",
            query,
            len(sparse_results),
            len(dense_results),
            len(top),
            duration_ms,
        )
        retriever_obs.update(
            output={
                "sparse_hits": len(sparse_results),
                "dense_hits": len(dense_results),
                "returned_hits": len(top),
                "top_passages": [
                    {"passage_id": item["passage_id"], "title": item["title"], "rrf_score": item["rrf_score"]}
                    for item in top
                ],
            }
        )
        return top, fused


async def search(
    session: AsyncSession,
    query: str,
    limit: int = 5,
    *,
    user_id: uuid.UUID | None = None,
) -> list[dict[str, Any]]:
    top, _ = await hybrid_search(session, query, limit, user_id=user_id)
    return top