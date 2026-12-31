"""The quote has to sit in the customer message, character for character."""

from __future__ import annotations

from collections.abc import Sequence

from contracts.interfaces import Turn


def evidence_holds(history: Sequence[Turn], message_id: int, quote: str) -> bool:
    """True when quote is a non-empty exact slice of that customer message."""
    if not isinstance(quote, str) or quote.strip() == "":
        return False
    if isinstance(message_id, bool) or not isinstance(message_id, int):
        return False
    for turn in history:
        if turn.message_id == message_id and turn.author == "customer":
            return quote in turn.body
    return False
