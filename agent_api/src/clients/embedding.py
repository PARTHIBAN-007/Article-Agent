from __future__ import annotations

from typing import Protocol
from loguru import logger
import httpx

class EmbeddingClient(Protocol):
    async def embed(self, text: list[str]) -> list[list[float]]:
        """Embed a Passages"""

    @property
    def dimension(self) -> int:
        """Vector Dimension of the Embedding Model"""

    @property
    def model_name(self) -> str:
        """Name of the Embedding Model"""



class OllamaEmbeddingClient:
    def __init__(self, base_url: str, model_name: str, dimension: int | None, headers: dict[str,str] | None = None, ):
        self._base_url = base_url
        self._model_name = model_name
        self._dimension = dimension
        self._client = httpx.AsyncClient(timeout= httpx.Timeout(180.0), headers= dict(headers) if headers else {})

    @property
    def model_name(self)-> str:
        return self._model_name

    @property
    def dimension(self) -> int:
        if self._dimension is None:
            raise RuntimeError(
                "OllamaEmbeddingClient.dimension is not known yet. "
                "Await `await client.probe_dimension()` or `await client.embed_batch(...)` first."
            )
        return self._dimension

    async def probe_dimension(self) -> int:
        """Fetch a single probe vector to discover and cache the embedding dimension."""
        if self._dimension is not None:
            return self._dimension

        vectors = await self._embed(["dimension probe"])
        if not vectors or not vectors[0]:
            raise RuntimeError("Ollama /api/embed returned an empty probe vector")

        self._dimension = len(vectors[0])
        return self._dimension

    async def _embed(self,text: list[str]) -> list[list[float]]:
        response = await self._client.post(
            f"{self._base_url}/api/embed",
            json = {
                "model": self.model_name,
                "input": text
            }
        )
        if response.status_code//100 != 2:
            body = response.text[:500]
            raise RuntimeError(
                f"Ollama /api/embed returned {response.status_code}: {body}"
            )
        data = response.json()
        logger.info(data.keys())
        embeddings = data.get("embeddings")
        if not isinstance(embeddings, list) or len(embeddings) != len(text):
            raise RuntimeError(
                f"Ollama /api/embed returned unexpected payload: {str(data)[:500]}"
            )
        return [list(map(float, vec)) for vec in embeddings]

    async def embed(self,text: list[str]) -> list[list[float]]:
        vectors = await self._embed(text)
        return vectors

    async def aclose(self) -> None:
        await self._client.aclose()


    
