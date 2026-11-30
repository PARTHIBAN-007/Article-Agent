from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.config import get_settings
from src.db.queries import search_passags_dense,search_passages_bm25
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


def _candidate(item: dict[str,Any], rrf_score: float) -> RetrievedCandidate:
    return RetrievedCandidate(
        passage_id= str(item["passage_id"]),
        text = str(item["text"]),
        title= str(item["title"]),
        author= item.get("author"),
        url = str(item["url"]),
        published_at= str(item["published_at"]),
        rrf_score= rrf_score,
    )

def compute_rrf(sparse_results: list[dict[str,Any]], dense_results: list[dict[str,Any]], k: int = 40) -> list[RetrievedCandidate]: 
    candidates: dict[str,RetrievedCandidate] = []

    for rank , item in enumerate(sparse_results,start = 1):
        pid = str(item["passage_id"])
        if pid in candidates:
            continue
        cand = _candidate(item, 1.0 / (k + rank))
        cand.sparse_rank = rank
        cand.sparse_rank = float(item.get("rank"),0.0)
        cand.source = "bm25"
        candidates[pid] = cand

    dense: set[str] = set()
    for rank, item in enumerate(dense_results,start = 1):
        pid = str(item["passage_id"])
        if pid in dense:
            continue
        dense.add(pid)
        if pid in candidates:
            cand = candidates[pid]
            cand.rrf_score += 1.0 / (k+rank)
        else:
            cand = _candidate(item, 1.0/ (k+rank))
            candidates[pid] = cand
        cand.dense_rank = rank
        cand.dense_score = float(item.get("rank",0.0))
        cand.source = "bm25+vector"

    return sorted(candidates.values(), key = lambda c: (-c.rrf_score , c.passage_id))

async def hybrid_search(
        session: AsyncSession,
        query: str,
        limit: int = 5,
        fetch_multiplier: int = 2,
        k: int | None = None,
) -> tuple[list[dict[str,Any]], list[dict[str,Any]]]:
    rrf_k = k or settings.rrf_k
    candidate_fetch_limit = max(limit * fetch_multiplier, 10)

    sparse_results = await search_passages_bm25(session, query, candidate_fetch_limit)
    query_embeddings = embed_text(query)
    (query_embedding, ) = query_embeddings["embeddings"]
    dense_results = await search_passags_dense(session, query_embedding , candidate_fetch_limit)

    fused = [
        asdict(c)
        for c in compute_rrf(sparse_results,dense_results, k = rrf_k)
    ]
    return fused[:limit] , fused

async def search(session: AsyncSession, query: str, limit: int = 5) -> list[dict[str, Any]]:
    top ,  _ = await hybrid_search(session,query,limit)
    return top