"""Example Solar data shared with the browser demo."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

CATALOG = json.loads(
    (Path(__file__).resolve().parents[2] / "web/src/demo/catalog.json").read_text(encoding="utf-8")
)
REFERENCE = datetime.fromisoformat("2027-01-12T10:42:00-06:00")
USERS = tuple(
    (user["name"].split()[0].lower() + "@demo.test", user["name"], user["role"])
    for user in CATALOG["users"]
)
PRODUCTS = {row[1] for row in CATALOG["cards"]}
STAGES = {row["id"]: row["key"] for row in CATALOG["stages"]}
CHATS = {row[0]: row for row in CATALOG["chats"]}
# Reserve 0100 to 0111 for the same conversations as in the browser.
ORDER = list(CHATS) + [i for i in range(1, len(CATALOG["cards"]) + 1) if i not in CHATS]
PHONES = {card: f"+1608555{number:04d}" for number, card in enumerate(ORDER, 100)}
# A qualifying deal without prior messages or proposals for the live smoke test.
SCRIPT_CARD = 14
SCRIPT_NAME = CATALOG["cards"][SCRIPT_CARD - 1][0]
SCRIPT_PHONE = PHONES[SCRIPT_CARD]


def demo_people() -> list[tuple[str, str, str]]:
    return [
        (name, PHONES[i], STAGES[stage])
        for i, (name, _, _, stage, _, _) in enumerate(CATALOG["cards"], 1)
    ]


def seeded_person_names() -> frozenset[str]:
    return frozenset({name for name, _, _ in demo_people()} | {name for _, name, _ in USERS})


def seeded_card_titles() -> frozenset[str]:
    return frozenset(PRODUCTS)


def local_time(stamp: str, now: datetime) -> datetime:
    """Keep the browser timeline relative to now. The UI renders it in US Central time."""
    return now + (datetime.fromisoformat(stamp) - REFERENCE)


def thread(card: int, now: datetime):
    """Yield the message author, timestamp, text and optional cited source."""
    if card == 10:
        for author, stamp, body, *extra in CATALOG["quoteConversation"]:
            yield author, local_time(stamp, now), body, bool(extra and extra[0])
        return
    _, author, stamp, seconds, body, *_ = CHATS[card]
    last = local_time(stamp, now)
    reply = last - timedelta(minutes=10) if author == "customer" else last
    yield "customer", reply - timedelta(seconds=seconds), CATALOG["openings"][str(card)], False
    if author == "customer":
        yield "user", reply, CATALOG["firstReplies"][str(card)], False
    yield author, last, body, False
