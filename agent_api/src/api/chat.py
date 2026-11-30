from fastapi import APIRouter
from pydantic import BaseModel, Field

from src.db.session import get_session
from src.retrieval.sparse import search


router = APIRouter()


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)


@router.post("", response_model=dict)
async def chat(request: ChatRequest) -> dict:
    async with get_session() as session:
        results = await search(session, request.message, limit=5)

    if not results:
        answer = "No matching articles are available in the current library yet."
    else:
        answer = "I found these relevant passages in your article library:\n\n"
        answer += "\n\n".join(
            f"**{result['title']}** — {result['text'][:700]}"
            for result in results
        )

    sources = [
        {
            "title": result["title"],
            "url": result["url"],
        }
        for result in results
    ]
    return {"answer": answer, "sources": sources}

