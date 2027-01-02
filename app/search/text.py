"""Query tokens for the `simple` text search. The GIN index stays as the contract defines it."""
from __future__ import annotations

import re
import unicodedata

from app.agent.vocabulary import CUSTOMER_STOP_WORDS, SOLAR_TERMS

# Letters and digits. Hyphen and percent split, matching the simple parser.
_TOKEN = re.compile(r"[^\W_]+")

# Query terms only. Common words would match almost every passage.
_STOPS = CUSTOMER_STOP_WORDS | frozenset(
    """
    the an of to for and or in on at by from with without is are was were be been
    this that these those it its as if then than into over under does do did how
    what which who whom whose why must can may not no yes also during after before
    out up down off all any some such only own same so too very just about will
    have has had you your we our they their them he she his her
    """.split()
)


def fold(text: str) -> str:
    """Lowercase and strip accents. Used for glossary lookups and embeddings."""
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
    """Keep literal terms alongside the corresponding English glossary terms."""
    terms: list[str] = []
    seen: set[str] = set()
    for match in _TOKEN.finditer(question.lower()):
        raw = match.group(0)
        if not is_content(raw):
            continue
        for term in (raw, SOLAR_TERMS.get(fold(raw), raw)):
            if term not in seen:
                seen.add(term)
                terms.append(term)
    return terms


def to_tsquery_or(question: str) -> str | None:
    """OR of content words. None when the question has no searchable term."""
    terms = sql_terms(question)
    if not terms:
        return None
    return " | ".join(terms)
