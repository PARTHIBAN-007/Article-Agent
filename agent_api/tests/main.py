import pytest

from src.services.fetcher import fetch_article
from src.services.parser import parse_html
from src.services.chunking import chunk_text
from src.services.embeddings import embed_text
from datetime import datetime
@pytest.mark.anyio
async def test_fetch_article() -> None:
    url = "https://parthiban-007.github.io/blog/llm-architectures/sarvam_30b/"
    page = await fetch_article(url)
    assert page.status_code == 200
    assert len(page.html) > 0

    parsed_content = parse_html(page.html, url, fallback_published_at=datetime.now())

    chunks = chunk_text(text = parsed_content, chunk_size=20000,chunk_overlap=50)
    print(await embed_text(chunks))




    

    

    
