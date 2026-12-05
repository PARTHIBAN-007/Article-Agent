from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import uuid
import xml.etree.ElementTree as ET

import httpx
import inngest
from loguru import logger

from src.db.queries import upsert_publication
from src.db.session import get_session
from src.inngest import (
    ARTICLE_DISCOVERED,
    PUBLICATION_ADDED,
    ArticleDiscovered,
    inngest_client,
)


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _parse_feed_date(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)

    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return datetime.now(timezone.utc)

    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


async def _discover_feed(feed_url: str) -> list[dict[str, object]]:
    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
        response = await client.get(feed_url)
        response.raise_for_status()

    root = ET.fromstring(response.text)
    discovered: list[dict[str, object]] = []

    for item in root.iter():
        if _local_name(item.tag) not in {"item", "entry"}:
            continue

        values: dict[str, str] = {}
        for child in item:
            name = _local_name(child.tag)
            if name == "link":
                link = child.attrib.get("href") or child.text or ""
                if link:
                    values["link"] = link
            elif name in {"title", "pubDate", "published", "updated", "guid", "id", "date"}:
                values[name] = (child.text or "").strip()

        url = values.get("link") or values.get("guid") or values.get("id")
        if not url:
            continue

        date_value = values.get("pubDate") or values.get("published") or values.get("updated") or values.get("date")
        discovered.append({
            "url": url,
            "title": values.get("title") or url,
            "published_at": _parse_feed_date(date_value).isoformat(),
            "canonical_id": hashlib.sha256(url.encode("utf-8")).hexdigest(),
        })

    return discovered


@inngest_client.create_function(
    fn_id="ingest-publication",
    trigger=inngest.TriggerEvent(event=PUBLICATION_ADDED),
)
async def insert_publication(ctx: inngest.Context) -> dict[str, object]:
    logger.info(f"insert_publication triggered with event: {ctx.event}")
    payload = ctx.event.data
    raw_user_id = payload.get("user_id")
    if not raw_user_id:
        raise ValueError("PublicationAdded event is missing user_id")
    user_id = uuid.UUID(str(raw_user_id))

    async def _insert_publication() -> str:
        async with get_session() as session:
            publication_id = await upsert_publication(
                session,
                user_id=user_id,
                slug=payload.get("slug") or payload["feed_url"],
                name=payload.get("name") or payload["feed_url"],
                feed_url=payload["feed_url"],
            )
            await session.commit()
            return str(publication_id)

    publication_id = await ctx.step.run("insert-publication", _insert_publication)

    feed_url = payload.get("feed_url")

    async def _discover() -> list[dict[str, object]]:
        if not feed_url:
            return []
        return await _discover_feed(feed_url)

    articles = await ctx.step.run("discover-publication-articles", _discover)

    outgoing = [
        inngest.Event(
            name=ARTICLE_DISCOVERED,
            data=ArticleDiscovered(
                canonical_id=str(article["canonical_id"]),
                publication_id=publication_id,
                user_id=user_id,
                url=str(article["url"]),
                title=str(article["title"]),
                published_at=datetime.fromisoformat(str(article["published_at"])),
                via="backfill",
            ).model_dump(mode="json"),
        )
        for article in articles
    ]

    sent_event_ids = await ctx.step.send_event("send-discovered-articles", outgoing)
    logger.info(
        f"Publication inserted with id: {publication_id}; "
        f"discovered {len(outgoing)} articles"
    )
    return {"publication_id": publication_id, "article_event_ids": sent_event_ids}


