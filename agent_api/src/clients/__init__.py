from __future__ import annotations

from src.clients.chat import (
    ChatClient,
    GroqChatClient,
    OllamaChatClient,
    OpenRouterChatClient,
)
from src.clients.embedding import EmbeddingClient, OllamaEmbeddingClient
from src.config import get_settings


def _unwrap_secret(value: object) -> str | None:
    if value is None:
        return None
    if hasattr(value, "get_secret_value"):
        return value.get_secret_value()
    return str(value)


def get_embedding_client() -> EmbeddingClient:
    settings = get_settings()
    if settings.embedding_provider == "ollama":
        return OllamaEmbeddingClient(
            base_url=settings.ollama_base_url,
            model_name=settings.ollama_embedding_model,
            dimension=settings.embedding_dimensions,
        )
    raise ValueError(f"Unsupported embedding provider: {settings.embedding_provider}")


def get_chat_client(provider: str | None = None) -> ChatClient:
    """Resolve and construct the configured ChatClient implementation."""
    settings = get_settings()
    selected = (provider or settings.chat_provider).strip().lower()

    if selected == "openrouter":
        return OpenRouterChatClient(
            base_url=settings.openrouter_base_url,
            api_key=_unwrap_secret(settings.openrouter_api_key),
            model_name=settings.openrouter_chat_model,
            max_tokens=settings.openrouter_max_tokens,
            fallback_models=settings.openrouter_fallback_models,
        )

    if selected == "groq":
        groq_api_key = _unwrap_secret(settings.groq_api_key)
        if not groq_api_key:
            raise ValueError("groq_api_key must be set when chat_provider='groq'")
        return GroqChatClient(
            base_url=settings.groq_base_url,
            api_key=groq_api_key,
            model_name=settings.groq_chat_model,
            max_tokens=settings.groq_max_tokens,
        )

    if selected == "ollama":
        return OllamaChatClient(
            base_url=settings.ollama_base_url,
            model_name=settings.ollama_chat_model,
            max_tokens=settings.ollama_chat_max_tokens,
        )

    raise ValueError(f"Unsupported chat provider: {selected}")


__all__ = [
    "ChatClient",
    "EmbeddingClient",
    "GroqChatClient",
    "OllamaChatClient",
    "OllamaEmbeddingClient",
    "OpenRouterChatClient",
    "get_chat_client",
    "get_embedding_client",
]
