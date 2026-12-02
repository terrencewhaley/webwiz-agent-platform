"""Split text into overlapping chunks sized for embedding + retrieval.

Target from the PRD: ~400 tokens per chunk with ~50 tokens of overlap.

We approximate tokens with words (English averages ~0.75 words per token),
which avoids pulling in `tiktoken` (a native wheel that also downloads its
encoding file at first use). Precision doesn't matter much here: the embedding
model accepts 8,191 tokens per input, far above our chunk size.

Overlap means a sentence straddling a chunk boundary appears intact in at least
one chunk, so retrieval doesn't miss facts that happen to land on the seam.
"""

WORDS_PER_TOKEN = 0.75
DEFAULT_CHUNK_TOKENS = 400
DEFAULT_OVERLAP_TOKENS = 50


def chunk_text(
    text: str,
    chunk_tokens: int = DEFAULT_CHUNK_TOKENS,
    overlap_tokens: int = DEFAULT_OVERLAP_TOKENS,
) -> list[str]:
    """Return word-window chunks of ~`chunk_tokens` with ~`overlap_tokens` overlap."""
    chunk_words = max(1, int(chunk_tokens * WORDS_PER_TOKEN))  # 400 -> 300 words
    overlap_words = int(overlap_tokens * WORDS_PER_TOKEN)  # 50 -> 37 words
    if overlap_words >= chunk_words:
        raise ValueError("overlap must be smaller than chunk size")

    words = text.split()
    if not words:
        return []

    step = chunk_words - overlap_words
    chunks: list[str] = []
    for start in range(0, len(words), step):
        chunks.append(" ".join(words[start : start + chunk_words]))
        if start + chunk_words >= len(words):
            break  # this window already reached the end; avoid a tiny tail chunk
    return chunks
