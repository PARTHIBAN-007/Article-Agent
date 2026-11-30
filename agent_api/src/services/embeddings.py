from __future__ import annotations

from typing import Any

from src.clients import get_embedding_client
from src.config import Settings, get_settings
from src.clients.embedding import EmbeddingClient
from src.config import get_settings

cfg  = get_settings( )
async def embed_text(
    texts: list[str],
    *,
    client: EmbeddingClient | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    batch_size = max(1, cfg.embedding_batch_size)
    price_per_million = getattr(cfg, "embedding_price_per_million_tokens", 0.0)

    if not texts:
        return {
            "embeddings": [],
            "usage": {
                "model": cfg.OLLAMA_EMBEDDING_MODEL_NAME,
                "input_tokens": 0,
                "output_tokens": 0,
                "est_usd": 0.0,
            },
        }

    owned_client = client is None
    active_client = client if client is not None else get_embedding_client()

    embeddings: list[list[float]] = []
    total_tokens = 0

    try:
        for start in range(0, len(texts), batch_size):
            batch = texts[start : start + batch_size]
            vectors = await active_client.embed(batch)
            embeddings.extend(vectors)
            # Approximate token count (~4 chars/token) when provider omits token usage.
            total_tokens += sum(max(1, (len(item) + 3) // 4) for item in batch)
    finally:
        if owned_client and hasattr(active_client, "aclose"):
            await active_client.aclose()

    est_usd = (total_tokens / 1_000_000) * price_per_million

    return {
        "embeddings": embeddings,
        "usage": {
            "model": cfg.OLLAMA_EMBEDDING_MODEL_NAME,
            "input_tokens": total_tokens,
            "output_tokens": 0,
            "est_usd": round(est_usd, 6),
        },
    }