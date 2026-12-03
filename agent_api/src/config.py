from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file="./.env", extra="ignore")
    OLLAMA_BASE_URL: str 
    OLLAMA_MODEL_NAME: str = "bge-m3:latest"
    OLLAMA_EMBEDDING_MODEL_NAME: str = "bge-m3:latest"

    user_agent: str = "article-agent/0.1 (welcome@articleagent.com)"
    request_timeout_s: float = 15.0
    max_article_bytes: int = 5_000_000

    concurrency_per_publication: int = 3
    ingest_runs_per_minute: int = 1
    priority_manual_s: int = 1
    priority_backfill_s: int = 10
    embedding_batch_size: int = 10
    chunk_size: int = 1200
    chunk_overlap_size: int = 150
    rrf_k: int = 60
    embedding_dimensions: int = 1536
    embedding_model: str = "bge-m3:latest"
    EMBEDDING_PROVIDER: str = "ollama"


    OPENROUTER_BASE_URL: str 
    OPENROUTER_API_KEY: str 
    OPENROUTER_MODEL_NAME: str 
    OPENROUTER_EMBEDDING_MODEL_NAME: str 
    OPENROUTER_MAX_TOKENS: int = 512
    OPENROUTER_FALLBACK_MODELS: list[str] = [
        "nvidia/nemotron-3.5-lightning:free",
        "baidu/ernie-5.5-flash-preview:free",
        "google/gemma-4-26b-a4b-it:free",
    ]

    POSTGRES_HOST: str 


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
