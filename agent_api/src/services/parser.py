from __future__ import annotations

import hashlib
from datetime import datetime
from zoneinfo import ZoneInfo

ist_time = datetime.now(ZoneInfo("Asia/Kolkata"))

import trafilatura
from loguru import logger
from pydantic import BaseModel

class ParsedArticle(BaseModel):
    title: str
    author: str | None
    published_at: datetime
    text: str
    content_hash: str

def _hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def parse_html(html: str, url : str, * ,fallback_published_at: datetime) -> ParsedArticle:
    text = trafilatura.extract(
        html,
        url = url,
        output_format = "markdown",
        include_comments = False,
        include_tables = False,
        favor_precision = True
    )

    if not text:
        logger.warning("HTML extraction returned empty content | url={}", url)
        raise ValueError(f"trafilatura could not extract any content from {url!r}")

    metadata = trafilatura.extract_metadata(html, default_url = url)
    title = (metadata.title if metadata else None) or url
    author = metadata.author if metadata else None
    published_at = fallback_published_at

    if metadata and metadata.date:
        try:
            date_text = metadata.date.strip()
            if date_text.endswith(("Z", "z")):
                date_text = f"{date_text[:-1]}+00:00"

            parsed_published_at = datetime.fromisoformat(date_text)
            if parsed_published_at.tzinfo is None:
                parsed_published_at = parsed_published_at.replace(tzinfo=ist_time.tzinfo)
            else:
                parsed_published_at = parsed_published_at.astimezone(ist_time.tzinfo)
            published_at = parsed_published_at
        except (AttributeError, TypeError, ValueError):
            pass

    return ParsedArticle(
        title = title,
        author = author,
        published_at= published_at,
        text = text,
        content_hash= _hash_text(text)
    )