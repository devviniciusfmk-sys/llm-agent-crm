"""Query tokens for the `simple` text search. The GIN index stays as the contract defines it."""
from __future__ import annotations

import re
import unicodedata

# Letters and digits. Hyphen and percent split, matching the simple parser.
_TOKEN = re.compile(r"[0-9a-záàâãäéèêëíìîïóòôõöúùûüçñ]+", re.IGNORECASE)

# Query side only. `simple` does not drop these, and an OR over "de" or "que"
# would touch almost every chunk.
_STOPS = frozenset(
    """
    a o os as um uma uns umas de da do das dos e em no na nos nas que se por para
    com sem ao aos ou ser sao são foi tem têm tem ha há nao não mais ja já ate até
    tambem também como mas sua seu suas seus este esta isso esse essa entre sobre
    pelo pela pelos pelas quando onde qual quais quanto quantos quanta quantas
    cada todo toda todos todas pode podem ele ela eles elas muito muitos pouco
    apenas contra desde durante dentro fora outro outra outros outras mesmo mesma
    the an of to for and or in on at by from with without is are was were be been
    this that these those it its as if then than into over under does do did how
    what which who whom whose why must can may not no yes also during after before
    out up down off all any some such only own same so too very just about will
    have has had you your we our they their them he she his her
    el la los las del y en una unos unas sin al es su sus lo mas más esta este
    esto ya muy si sobre porque hay son está estan están fue han ha le les mi tu
    cual cuales cuanto cuantos cuanta cuantas
    """.split()
)


def fold(text: str) -> str:
    """Lowercase and strip accents. Used by the embedder, not by the SQL tokens."""
    normalized = unicodedata.normalize("NFKD", text.lower())
    return "".join(char for char in normalized if not unicodedata.combining(char))


def ordered_tokens(text: str) -> list[str]:
    """Left-to-right tokens, lowercased, as the simple parser would see them."""
    return [match.group(0).lower() for match in _TOKEN.finditer(text)]


def simple_tokens(text: str) -> set[str]:
    """Tokens the `simple` configuration stores, including short words."""
    return set(ordered_tokens(text))


def is_content(token: str) -> bool:
    return len(token) >= 2 and fold(token) not in _STOPS


def sql_terms(question: str) -> list[str]:
    """Content words, in order, accents preserved so they match the stored vector."""
    terms: list[str] = []
    seen: set[str] = set()
    for match in _TOKEN.finditer(question.lower()):
        raw = match.group(0)
        if not is_content(raw):
            continue
        if raw not in seen:
            seen.add(raw)
            terms.append(raw)
    return terms


def to_tsquery_or(question: str) -> str | None:
    """OR of content words. None when the question has no searchable term."""
    terms = sql_terms(question)
    if not terms:
        return None
    return " | ".join(terms)
