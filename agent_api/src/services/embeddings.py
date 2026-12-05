from __future__ import annotations

import time
from typing import Any

from loguru import logger

from src.clients import get_embedding_client
from src.clients.embedding import EmbeddingClient
from src.config import Settings, get_settings
from src.observability import observe_span


async def embed_text(
    texts: list[str],
    *,
    client: EmbeddingClient | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    batch_size = max(1, cfg.embedding_batch_size)
    price_per_million = getattr(cfg, "embedding_price_per_million_tokens", 0.0)

    if not texts:
        return {
            "embeddings": [],
            "usage": {
                "model": cfg.ollama_embedding_model,
                "input_tokens": 0,
                "output_tokens": 0,
                "est_usd": 0.0,
            },
        }

    owned_client = client is None
    active_client = client if client is not None else get_embedding_client()

    embeddings: list[list[float]] = []
    total_tokens = 0

    with observe_span(
        "embed-text",
        as_type="embedding",
        input={"text_count": len(texts), "batch_size": batch_size},
        model=cfg.ollama_embedding_model,
    ) as embed_obs:
        started = time.perf_counter()
        try:
            for start in range(0, len(texts), batch_size):
                batch = texts[start : start + batch_size]
                vectors = await active_client.embed(batch)
                embeddings.extend(vectors)
                # Approximate token count (~4 chars/token) when provider omits token usage.
                total_tokens += sum(max(1, (len(item) + 3) // 4) for item in batch)
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.info(
                "Embeddings generated | model={} | texts={} | est_tokens={} | duration_ms={}",
                cfg.ollama_embedding_model,
                len(embeddings),
                total_tokens,
                duration_ms,
            )
            embed_obs.update(
                output={"embedding_count": len(embeddings)},
                usage_details={"input": total_tokens, "total": total_tokens},
            )
        except Exception as exc:
            logger.exception("Embedding generation failed | model={} | texts={}", cfg.ollama_embedding_model, len(texts))
            embed_obs.update(level="ERROR", status_message=str(exc))
            raise
        finally:
            if owned_client and hasattr(active_client, "aclose"):
                await active_client.aclose()

    est_usd = (total_tokens / 1_000_000) * price_per_million

    return {
        "embeddings": embeddings,
        "usage": {
            "model": cfg.ollama_embedding_model,
            "input_tokens": total_tokens,
            "output_tokens": 0,
            "est_usd": round(est_usd, 6),
        },
    }
