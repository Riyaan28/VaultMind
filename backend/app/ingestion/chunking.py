"""
Character-based chunking with overlap.

Deliberately simple (no sentence/paragraph-aware splitting yet) --
good enough for Phase 5 retrieval quality, and char_start/char_end are
exactly what Phase 9's provenance system needs to point back to the
source document.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ChunkSpan:
    index: int
    text: str
    char_start: int
    char_end: int


class InvalidChunkConfigError(ValueError):
    pass


def chunk_text(text: str, chunk_size: int, overlap: int) -> list[ChunkSpan]:
    """
    Splits `text` into overlapping windows of `chunk_size` characters,
    advancing by (chunk_size - overlap) each step. Whitespace-only
    trailing chunks are dropped.
    """
    if chunk_size <= 0:
        raise InvalidChunkConfigError("chunk_size must be positive")
    if overlap < 0 or overlap >= chunk_size:
        raise InvalidChunkConfigError("overlap must be >= 0 and < chunk_size")

    text = text.strip()
    if not text:
        return []

    stride = chunk_size - overlap
    spans: list[ChunkSpan] = []
    index = 0
    start = 0
    length = len(text)

    while start < length:
        end = min(start + chunk_size, length)
        piece = text[start:end]
        if piece.strip():
            spans.append(ChunkSpan(index=index, text=piece, char_start=start, char_end=end))
            index += 1
        if end == length:
            break
        start += stride

    return spans