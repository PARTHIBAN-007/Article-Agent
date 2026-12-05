from loguru import logger

_SEPARATORS: tuple[str, ...] = ("\n\n", "\n", ". ", " ")


def _recursive_split(text: str, max_len: int, separators: tuple[str, ...] = _SEPARATORS) -> list[str]:
    """Recursively split text along structural boundaries without exceeding max_len."""
    text = text.strip()
    if not text:
        return []
    if len(text) <= max_len:
        return [text]

    for idx, sep in enumerate(separators):
        if sep not in text:
            continue

        joiner = " " if sep == ". " else sep
        parts = [
            f"{p.strip()}." if sep == ". " and i < text.count(sep) and not p.strip().endswith(".") else p.strip()
            for i, p in enumerate(text.split(sep))
            if p.strip()
        ]
        if len(parts) <= 1:
            continue

        chunks: list[str] = []
        current = ""
        for part in parts:
            candidate = f"{current}{joiner}{part}" if current else part
            if len(candidate) <= max_len:
                current = candidate
            else:
                if current:
                    chunks.append(current)
                    current = ""
                if len(part) <= max_len:
                    current = part
                else:
                    chunks.extend(_recursive_split(part, max_len, separators[idx + 1 :]))
        if current:
            chunks.append(current)
        return chunks

    return [text[i : i + max_len] for i in range(0, len(text), max_len)]


def _split_sections(text: str) -> list[tuple[str, str]]:
    """Group Markdown text into (heading, body) pairs."""
    sections: list[tuple[str, str]] = []
    heading = ""
    lines: list[str] = []
    in_code = False

    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_code = not in_code
        elif not in_code and line.startswith("#") and line.lstrip("#").startswith(" "):
            body = "\n".join(lines).strip()
            if body:
                sections.append((heading, body))
            lines = []
            heading = line.lstrip("#").strip()
            continue
        lines.append(line)

    body = "\n".join(lines).strip()
    if body:
        sections.append((heading, body))
    return sections


def chunk_text(
    text: str,
    chunk_size: int,
    chunk_overlap: int,
    *,
    title: str = "",
    min_chunk_size: int = 200,
) -> list[str]:
    """Split Markdown text into structure-aware chunks prefixed with '[Title > Section]'."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be in [0, chunk_size)")
    if min_chunk_size <= 0:
        raise ValueError("min_chunk_size must be positive")
    if not text.strip():
        return []

    chunks: list[str] = []
    clean_title = title.strip()

    for heading, body in _split_sections(text):
        header_parts = [p for p in (clean_title, heading) if p]
        if len(header_parts) == 2 and header_parts[0].casefold() == header_parts[1].casefold():
            header_parts = [header_parts[0]]
        prefix = f"[{' > '.join(header_parts)}]\n\n" if header_parts else ""

        budget = max(1, chunk_size - len(prefix))
        split_budget = max(1, budget - chunk_overlap) if chunk_overlap < budget else budget
        pieces = _recursive_split(body, split_budget)

        # Merge tiny trailing pieces into the previous chunk when they fit.
        merged: list[str] = []
        for piece in pieces:
            if merged and len(piece) < min_chunk_size and len(merged[-1]) + 2 + len(piece) <= budget:
                merged[-1] = f"{merged[-1]}\n\n{piece}"
            else:
                merged.append(piece)

        prev = ""
        for piece in merged:
            if prev and chunk_overlap > 0:
                overlap_budget = min(chunk_overlap, max(0, budget - len(piece) - 1))
                tail = prev[-overlap_budget:].lstrip() if overlap_budget > 0 else ""
                body_text = f"{tail} {piece}".strip() if tail else piece
            else:
                body_text = piece
            chunks.append(f"{prefix}{body_text}")
            prev = piece

    logger.debug("Chunking complete | total_chunks={}", len(chunks))
    return chunks
