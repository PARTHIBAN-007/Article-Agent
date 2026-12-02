from __future__ import annotations
from loguru import logger


def chunk_text(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    logger.info("Validating chunk parameters | chunk_size={} | chunk_overlap={}", chunk_size, chunk_overlap)

    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if chunk_overlap < 0:
        raise ValueError("chunk_overlap must be non-negative")
    if chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be smaller than chunk_size")

    words = text.split()
    if not words:
        return []

    chunks: list[str] = []
    start = 0

    while start < len(words):
        current: list[str] = []
        length = 0
        end = start

        while end < len(words):
            word = words[end]
            added = len(word) + (1 if current else 0)
            if current and length + added > chunk_size:
                break
            length += added
            current.append(word)
            end += 1

        # Guarantee progress even if a single word exceeds chunk_size.
        if not current and end < len(words):
            current = [words[end]]
            end += 1

        chunks.append(" ".join(current))

        if end >= len(words):
            break

        overlap_len = 0
        j = end - 1
        while j > start and overlap_len < chunk_overlap:
            word_cost = len(words[j]) + (1 if overlap_len > 0 else 0)
            if overlap_len + word_cost > chunk_overlap:
                break
            overlap_len += word_cost
            j -= 1

        next_start = j + 1 if overlap_len > 0 else end
        start = max(next_start, start + 1)

    return chunks