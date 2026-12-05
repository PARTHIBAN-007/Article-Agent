from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file="./.env", extra="ignore")
    
    # HTTP & Ingestion
    user_agent: str = "article-agent/0.1 (welcome@articleagent.com)"
    request_timeout_s: float = Field(default=15.0, gt=0)
    max_article_bytes: int = Field(default=5_000_000, gt=0)
    concurrency_per_publication: int = Field(default=3, ge=1)
    ingest_runs_per_minute: int = Field(default=1, ge=1)
    priority_manual_s: int = Field(default=1, ge=0)
    priority_backfill_s: int = Field(default=10, ge=0)

    # Chunking & Retrieval
    chunk_size: int = Field(default=2400, gt=0)
    chunk_overlap_size: int = Field(default=300, ge=0)
    min_chunk_size: int = Field(default=200, gt=0)
    rrf_k: int = Field(default=60, gt=0)

    # Providers
    chat_provider: Literal["openrouter", "groq", "ollama"] = "groq"
    embedding_provider: Literal["ollama", "openrouter"] = "ollama"


    # Embedding Shared & Migration Controls
    embedding_dimensions: int = Field(default=1024, gt=0)
    embedding_batch_size: int = Field(default=10, ge=1)

    # OpenRouter
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_api_key: SecretStr | None = None
    openrouter_chat_model: str = "meta-llama/llama-3.3-70b-instruct"
    openrouter_embedding_model: str = "baai/bge-m3"
    openrouter_max_tokens: int = Field(default=512, gt=0)
    openrouter_context_window: int = Field(default=131_072, gt=0)
    openrouter_fallback_models: list[str] = Field(default_factory=list)

    # Groq
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_api_key: SecretStr | None = None
    groq_chat_model: str = "qwen/qwen3.8-27b"
    groq_max_tokens: int = Field(default=4096, gt=0)
    groq_context_window: int = Field(default=10_000, gt=0)

    # Ollama
    ollama_base_url: str = "http://localhost:11434"
    ollama_chat_model: str = "llama3.2:latest"
    ollama_embedding_model: str = "bge-m3:latest"
    ollama_chat_max_tokens: int = Field(default=1024, gt=0)
    ollama_chat_context_window: int = Field(default=131_072, gt=0)

    # Database
    postgres_host: str
    db_echo: bool = False

    # Agent & Context Window Controls
    agent_max_steps: int = Field(default=7, ge=1, le=20)
    context_summarize_ratio: float = Field(default=0.75, gt=0.1, lt=0.95)

    # Observability (Langfuse)
    langfuse_enabled: bool = False
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_base_url: str = "http://localhost:3000"
    langfuse_environment: str = "local"
    langfuse_prompt_name: str = "article-assistant-system"
    langfuse_prompt_label: str = "production"
    langfuse_prompt_cache_ttl_s: int = Field(default=60, ge=0)

    # Auth / JWT
    jwt_secret_key: SecretStr = Field(default=SecretStr("change-me-in-env-use-32-plus-random-bytes"))
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = Field(default=1440, gt=0)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
