"""Reciprocal rank fusion. The cutoffs were frozen on the original development questions."""
from __future__ import annotations

from collections.abc import Sequence

# Standard smoothing. A chunk at rank r on one list scores 1 / (RRF_K + r).
RRF_K = 60
POOL = 20
# Rank 8 on a single list still passes. Rank 9 on only one list does not.
MIN_SCORE = 1.0 / (RRF_K + 8)
# Cosine floor for the vector list. Set so an unrelated question adds no neighbor.
# Checked against the 30 dev questions before the eval set was frozen.
MIN_COSINE = 0.42


def fuse(
    text_ids: Sequence[int],
    vector_ids: Sequence[int],
    *,
    k: int = RRF_K,
    min_score: float = MIN_SCORE,
) -> list[tuple[int, float]]:
    """Sum inverse ranks, drop weak scores, break remaining ties by chunk id."""
    scores: dict[int, float] = {}
    for rank, chunk_id in enumerate(text_ids, start=1):
        scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
    for rank, chunk_id in enumerate(vector_ids, start=1):
        scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
    ranked = [(chunk_id, score) for chunk_id, score in scores.items() if score >= min_score]
    ranked.sort(key=lambda item: (-item[1], item[0]))
    return ranked
