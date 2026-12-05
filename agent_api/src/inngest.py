import inngest
from loguru import logger

inngest_client = inngest.Inngest(
    app_id= "Article-Agent",
    logger = logger,
    is_production= False,
)

from typing import Literal
DiscoverySource = Literal["rss", "backfill", "manual", "poll"]


PUBLICATION_ADDED = "publication.added"
ARTICLE_DISCOVERED = "article.discovered"
ARTICLE_INGESTED = "article.ingested"
ARTICLE_UPDATED = "article.updated"

from datetime import datetime

from pydantic import BaseModel
from uuid import UUID

class PublicationAdded(BaseModel):
    """FastAPI endpoint -> discovery/backfill. Kicks off ingestion for one publication."""

    feed_url: str
    name: str | None = None
    slug: str | list[str] | None = None
    user_id: UUID | None = None


class ArticleDiscovered(BaseModel):
    """discovery/backfill/freshness -> ingest. One candidate article to fetch."""

    canonical_id: str
    publication_id: UUID
    user_id: UUID
    url: str
    title: str
    published_at: datetime
    via: DiscoverySource


class ArticleIngested(BaseModel):
    """ingest -> anyone listening. An article's passages are now persisted."""

    canonical_id: str
    article_id: UUID
    content_hash: str
    passage_count: int


class ArticleUpdated(BaseModel):
    """ingest -> anyone listening. An article's passages were superseded and updated."""

    canonical_id: str
    article_id: UUID
    content_hash: str
    passage_count: int