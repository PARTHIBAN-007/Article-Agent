import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from loguru import logger

from src.auth import get_current_user
from src.db.models import User
from src.db.session import get_session
from src.db.queries import delete_publication, list_publications
from src.inngest import inngest_client, PUBLICATION_ADDED, PublicationAdded
import inngest


router = APIRouter()


@router.get("", response_model=list[dict])
async def list_publications_endpoint(
    current_user: User = Depends(get_current_user),
) -> list[dict]:
    async with get_session() as session:
        publications = await list_publications(session, user_id=current_user.id)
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
async def add_publication(
    payload: PublicationAdded,
    current_user: User = Depends(get_current_user),
):
    feed_url = payload.feed_url.strip()
    if not feed_url:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="feed_url must not be empty")

    event = inngest.Event(
        name=PUBLICATION_ADDED,
        data=payload.model_copy(update={"feed_url": feed_url, "user_id": current_user.id}).model_dump(mode="json"),
    )
    event_ids = await inngest_client.send(event)
    event_id = event_ids[0] if event_ids else None
    logger.info(
        "Publication queued for ingestion | user_id={} | feed_url={} | event_id={}",
        current_user.id,
        feed_url,
        event_id,
    )
    return {"id": event_id, "status": "started"}


@router.delete("/{publication_id}", response_model=dict)
async def remove_publication(
    publication_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
) -> dict[str, object]:
    async with get_session() as session:
        deleted = await delete_publication(session, publication_id, current_user.id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Publication not found")
        await session.commit()
    return {"deleted": True, "publication_id": str(publication_id)}

