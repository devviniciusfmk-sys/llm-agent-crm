"""Select whole sentences from cited documents. Never assemble a fact from loose words."""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

_BOUNDARY = re.compile(r"(?<=[.!?])\s+")
# Normalize equivalent predicates, leaving the subject and all qualifiers in order.
# This is a deliberately small grammar. Its output is only a lookup key.
_ZERO_PRICE = re.compile(
    r"\b(?:is (?:free(?: of charge)?|at no (?:cost|charge))|costs nothing|"
    r"é (?:gratuit[oa]|grátis|de graça|sem custo)|não (?:tem custo|é cobrad[oa])|"
    r"es (?:gratuit[oa]|gratis|sin (?:costo|coste|cargo))|no tiene (?:costo|coste|cargo))\Z"
)
_NO_CHARGE_FOR = re.compile(r"there is no (?:charge|fee|cost) for (.+)\Z")
_CHANNEL = re.compile(
    r"^(?:atendemos|(?:nuestra atención|nuestro servicio) es|(?:nos puede contactar|contáctenos)) "
    r"(?:por|vía|a través de) (.+)\Z"
)


def _key(text: str) -> str:
    text = " ".join(unicodedata.normalize("NFC", text).casefold().split())
    if text.endswith("."):
        text = text[:-1]
    return text


def _equivalent(left: str, right: str) -> bool:
    if left == right:
        return True
    # Only a statement can support a restatement. Preserve questions, decimal
    # separators, signs, units and word order, including the scope of negation.
    if any(mark in left or mark in right for mark in "?!¿¡"):
        return False
    a, b = _CHANNEL.fullmatch(left), _CHANNEL.fullmatch(right)
    if a and b and a[1] == b[1]:
        return True
    subject = _price_subject(left)
    return bool(subject) and subject == _price_subject(right)


def _price_subject(text: str) -> str | None:
    before = _NO_CHARGE_FOR.fullmatch(text)
    if before:
        return before[1]
    predicate = _ZERO_PRICE.search(text)
    if predicate and predicate.start():
        return text[:predicate.start()].strip()
    return None


def supported_text(reply: str, bodies: Sequence[str]) -> str | None:
    """Return the original wording for an unambiguous quote or a simple restatement."""
    if not bodies or not reply.strip():
        return None
    # A full passage retains its original layout and context.
    for body in bodies:
        if _key(body) == _key(reply) and body.strip():
            return body.strip()
    sentences = [s for body in bodies for s in _BOUNDARY.split(body.strip()) if s]
    chosen = []
    for part in _BOUNDARY.split(reply.strip()):
        key = _key(part)
        matches = {s for s in sentences if _equivalent(key, _key(s))}
        if len(matches) != 1:
            return None
        chosen.append(matches.pop())
    return " ".join(chosen)


def passage_before_extra_text(reply: str, bodies: Sequence[str]) -> str | None:
    """Keep a complete cited passage, never a prefix cut out of a longer condition.

    Even a harmless-looking addition needs a handoff. The caller must discard it.
    """
    if len(bodies) != 1:
        return None
    body = bodies[0].strip()
    if not body.endswith((".", "!", "?")):
        return None
    if reply.strip().startswith(body) and reply.strip()[len(body):].strip():
        return body
    return None
