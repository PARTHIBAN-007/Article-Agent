from __future__ import annotations


from src.config import get_settings
settings = get_settings()

from src.clients.embedding import EmbeddingClient , OllamaEmbeddingClient

def get_embedding_client() -> EmbeddingClient:
    if settings.EMBEDDING_PROVIDER == "ollama":
        return OllamaEmbeddingClient(
                    base_url= settings.OLLAMA_BASE_URL,
                    model_name= settings.OLLAMA_MODEL_NAME,
                    dimension= settings.embedding_dimensions,
                )
    raise ValueError("No Embedding Client")


__all__ = [
    "get_embedding_client"
]




    
    