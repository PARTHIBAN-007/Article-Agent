from fastapi import APIRouter
from pydantic import BaseModel, Field

from src.db.queries import insert_publication, list_publications
from src.db.session import get_session


router = APIRouter()


class PublicationCreate(BaseModel):
    name: str = Field(min_length=1)
    slug: str | list[str] = Field(min_length=1)
    feed_url: str | None = None


@router.get("", response_model=list[dict])
async def get_publications() -> list[dict]:
    async with get_session() as session:
        publications = await list_publications(session)

    return [
        {
            "id": str(publication.id),
            "name": publication.name,
            "slug": publication.slug,
            "feed_url": publication.feed_url,
        }
        for publication in publications
    ]


@router.post("", response_model=dict)
async def add_publication(payload: PublicationCreate) -> dict:
    async with get_session() as session:
        publication_id = await insert_publication(
            session,
            name=payload.name.strip(),
            slug=payload.slug,
            feed_url=payload.feed_url,
        )
        await session.commit()

    return {"id": str(publication_id)}
