from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from src.db.models import Publication
from src.db.session import get_session
from src.db.queries import get_publication_by_feed_url, get_publication_by_slug
from src.inngest import inngest_client, PUBLICATION_ADDED, PublicationAdded
import inngest


router = APIRouter()


@router.get("", response_model=list[dict])
async def list_publications() -> list[dict]:
    async with get_session() as session:
        publications = await session.execute(Publication.__table__.select())
        return [
            {
                "id": str(row.id),
                "name": row.name,
                "slug": row.slug,
                "feed_url": row.feed_url,
            }
            for row in publications
        ]


@router.post("", response_model=list[str])
async def add_publication(payload: PublicationAdded):
    if not payload.feed_url.strip():
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="feed_url must not be empty")

    async with get_session() as session:
        existing = await get_publication_by_feed_url(session, payload.feed_url.strip())
        if existing is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A publication with this feed_url already exists")

        if payload.slug:
            existing = await get_publication_by_slug(session, payload.slug)
            if existing is not None:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A publication with this slug already exists")

    event = inngest.Event(
        name=PUBLICATION_ADDED,
        data=payload.model_dump(mode="json"),
    )
    return await inngest_client.send(event)

