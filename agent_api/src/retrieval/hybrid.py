from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass
from typing import Any

from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import get_settings
from src.db.queries import search_passags_dense, search_passages_bm25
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
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rrf_k = k if k is not None else getattr(settings, "rrf_k", 60)
    candidate_fetch_limit = max(limit * fetch_multiplier, 10)

    sparse_results = await search_passages_bm25(session, query, candidate_fetch_limit)
    dense_results: list[dict[str, Any]] = []
    try:
        query_embedding_result = await embed_text([query])
        query_embedding = query_embedding_result["embeddings"][0]
        dense_results = await search_passags_dense(session, query_embedding, candidate_fetch_limit)
    except Exception as exc:
        logger.warning("Dense retrieval unavailable; falling back to BM25 only: {}", exc)

    fused = [asdict(candidate) for candidate in compute_rrf(sparse_results, dense_results, k=rrf_k)]
    return fused[:limit], fused


async def search(session: AsyncSession, query: str, limit: int = 5) -> list[dict[str, Any]]:
    top, _ = await hybrid_search(session, query, limit)
    return top