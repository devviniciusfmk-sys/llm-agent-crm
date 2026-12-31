"""Local lexical hash stored in vector(384).

BLAKE2s over tokens, plus a small pt/en/es solar word list. This is not a
neural embedding. Hybrid search means this hash together with the text index.
"""
from __future__ import annotations

import hashlib
import math

from app.search.text import fold, is_content, ordered_tokens

DIM = 384

# Canonical form, then the surface words (already folded). Same vector for a
# Portuguese term and its English or Spanish gloss.
_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("garantia", ("garantia", "garantias", "warranty", "warranties")),
    ("painel", ("painel", "paineis", "panel", "panels", "modulo", "modulos", "module", "modules")),
    ("inversor", ("inversor", "inversores", "inverter", "inverters")),
    ("microinversor", ("microinversor", "microinversores", "microinverter", "microinverters")),
    ("financiamento", ("financiamento", "financing", "financiamiento")),
    ("parcela", ("parcela", "parcelas", "installment", "installments")),
    ("instalacao", ("instalacao", "installation", "instalacion")),
    ("manutencao", ("manutencao", "maintenance", "mantenimiento", "upkeep")),
    ("limpeza", ("limpeza", "cleaning", "limpieza")),
    ("visita", ("visita", "visitas", "visit", "visits", "call")),
    ("telhado", ("telhado", "telha", "roof", "tejado", "teja")),
    ("ano", ("ano", "anos", "year", "years")),
    ("potencia", ("potencia", "power")),
    ("ventilacao", ("ventilacao", "ventilation")),
    ("extra", ("extra", "adicional", "additional")),
    ("preco", ("preco", "price", "cost", "costs")),
    ("residencial", ("residencial", "residential")),
    ("granizo", ("granizo", "hail")),
    ("amianto", ("amianto", "asbestos")),
)

_CANONICAL = {word: canonical for canonical, words in _GROUPS for word in words}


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
        canonical = _CANONICAL.get(token, token)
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
