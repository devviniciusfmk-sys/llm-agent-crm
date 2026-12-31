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


_WORD = re.compile(r"\w+")
# Answer particles can refer to a missing question even when the imported
# document has lost its heading. Their length does not disambiguate the answer.
_AFFIRMATIVE = re.compile(r"\b(?:sim|sí|yes|yep|yeah)\b")
_ELLIPTICAL = re.compile(
    r"^(?:of course|certainly|absolutely|definitely|sure|we (?:do|can|will)$|"
    r"it is|you can|por supuesto|desde luego|com certeza|claro|sem dúvida|"
    r"sin duda|certamente|seguro|seguramente|é possível|es posible)\b"
)


def question_heading(*labels: str) -> bool:
    """A question outside the body would disappear from the outgoing quotation."""
    return any("?" in label or "¿" in label for label in labels if label)


def _standalone(text: str) -> bool:
    """An answer needs its own question in the same passage, not just a citation."""
    if len(_WORD.findall(text)) < 2:
        return False
    first = _BOUNDARY.split(text.strip(), maxsplit=1)[0]
    if first.endswith("?"):
        return True
    words = " ".join(_WORD.findall(_key(first)))
    return not (_AFFIRMATIVE.search(words) or _ELLIPTICAL.match(words))


def _in_context(body: str, parts: list[str]) -> str | None:
    # These are candidate boundaries, not permission to cut the document there.
    sentences = _BOUNDARY.split(body)
    size = len(parts)
    for start in range(len(sentences) - size + 1):
        window = sentences[start:start + size]
        if not all(_equivalent(key, _key(s)) for key, s in zip(parts, window, strict=True)):
            continue
        # An answer taken out of its question can confirm an unrelated request.
        if start and sentences[start - 1].endswith("?"):
            continue
        return body
    return None


def supported_text(reply: str, bodies: Sequence[str]) -> str | None:
    """Match one continuous span but send its entire source, including every condition."""
    if not bodies or not _standalone(reply):
        return None
    parts = [_key(s) for s in _BOUNDARY.split(reply.strip())]
    matches = set()
    for raw in bodies:
        body = raw.strip()
        if not _standalone(body):
            continue
        matched = _in_context(body, parts)
        if matched and len(matched) <= 4096:
            matches.add(matched)
    return matches.pop() if len(matches) == 1 else None


def passage_before_extra_text(reply: str, bodies: Sequence[str]) -> str | None:
    """Keep a complete cited passage, never a prefix cut out of a longer condition.

    Even a harmless-looking addition needs a handoff. The caller must discard it.
    """
    if len(bodies) != 1:
        return None
    body = bodies[0].strip()
    if not body.endswith((".", "!", "?")) or supported_text(body, bodies) is None:
        return None
    if reply.strip().startswith(body) and reply.strip()[len(body):].strip():
        return body
    return None
