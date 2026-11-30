"""Rerank retrieved chunks with a local cross-encoder (FastEmbed, ONNX: no API key, no PyTorch).

Cosine similarity compares two embeddings made separately, so a chunk about the same topic
scores almost as high as one that answers the question (measured: the ranges overlap). A
cross-encoder reads the question and the chunk together and scores how well that chunk answers
that question, so a threshold on its score can drop "related, but not an answer" chunks.

The model is downloaded once (~80 MB) and loaded once per process.
"""

import asyncio
import math
from functools import cache

from fastembed.rerank.cross_encoder import TextCrossEncoder

from app.agent.schemas.resolution import RetrievedChunks


# Python بتنشئ الـModel وبتحتفظ فيها بالذاكرة.
@cache
def _cross_encoder(model_name: str) -> TextCrossEncoder:
    return TextCrossEncoder(model_name=model_name)


# تحويل كل رقم إلى قيمة بين 0 و1
def _probability(logit: float) -> float:
    """The cross-encoder gives a raw score (a logit); 0 to 1 is easier to set a threshold on."""
    return 1 / (1 + math.exp(-logit))


async def rerank_chunks(
    query: str, chunks: list[RetrievedChunks], model_name: str
) -> list[RetrievedChunks]:
    """`chunks` with a `rerank_score`, best first. Scoring runs in a thread: it's CPU work."""
    if not chunks:
        return []

    def score() -> list[float]:
        model = _cross_encoder(model_name)
        return list(model.rerank(query, [chunk["content"] for chunk in chunks]))

    # execute in thread since it consume memory and CPU its local model
    logits = await asyncio.to_thread(score)
    scored = [
        {**chunk, "rerank_score": round(_probability(logit), 4)}
        for chunk, logit in zip(chunks, logits, strict=True)
    ]
    return sorted(scored, key=lambda chunk: chunk["rerank_score"], reverse=True)
