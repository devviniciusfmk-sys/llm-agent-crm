"""Local lexical hash stored in vector(384).

BLAKE2s over tokens, plus a multilingual solar glossary. This is not a
neural embedding. Hybrid search means this hash together with the text index.
"""
from __future__ import annotations

import hashlib
import math

from app.agent.vocabulary import SOLAR_TERMS
from app.search.text import fold, is_content, ordered_tokens

DIM = 384


def _accumulate(vector: list[float], key: str, weight: float) -> None:
    digest = hashlib.blake2s(key.encode("utf-8"), digest_size=8).digest()
    bucket = int.from_bytes(digest[:4], "little") % DIM
    sign = 1.0 if digest[4] & 1 else -1.0
    vector[bucket] += sign * weight


def embed(text: str) -> list[float]:
    """Unit vector. The same function embeds chunks and questions."""
    vector = [0.0] * DIM
    canonicals: list[str] = []
    for raw in ordered_tokens(text):
        if not is_content(raw):
            continue
        token = fold(raw)
        canonical = SOLAR_TERMS.get(token, token)
        canonicals.append(canonical)
        _accumulate(vector, "w:" + canonical, 2.5)
        if canonical != token:
            _accumulate(vector, "s:" + token, 0.5)
    for left, right in zip(canonicals, canonicals[1:], strict=False):
        _accumulate(vector, "b:" + left + "_" + right, 1.0)
    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0.0:
        return vector
    return [value / norm for value in vector]


def cosine(left: list[float], right: list[float]) -> float:
    return sum(a * b for a, b in zip(left, right, strict=True))
