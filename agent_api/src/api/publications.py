from fastapi import APIRouter, HTTPException, status

from src.db.session import get_session
from src.db.queries import list_publications
from src.inngest import inngest_client, PUBLICATION_ADDED, PublicationAdded
import inngest


router = APIRouter()


@router.get("", response_model=list[dict])
async def list_publications_endpoint() -> list[dict]:
    async with get_session() as session:
        publications = await list_publications(session)
        return [
            {
                "id": str(row.id),
                "name": row.name,
                "slug": row.slug,
                "feed_url": row.feed_url,
            }
            for row in publications
        ]


@router.post("", response_model=dict)
async def add_publication(payload: PublicationAdded):
    feed_url = payload.feed_url.strip()
    if not feed_url:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="feed_url must not be empty")

    event = inngest.Event(
        name=PUBLICATION_ADDED,
        data=payload.model_copy(update={"feed_url": feed_url}).model_dump(mode="json"),
    )
    event_ids = await inngest_client.send(event)
    event_id = event_ids[0] if event_ids else None
    return {"id": event_id, "status": "started"}

