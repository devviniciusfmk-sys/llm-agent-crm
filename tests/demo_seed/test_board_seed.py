"""Seeded board: Novo has a price, and person names do not repeat the header badge."""

from __future__ import annotations

import random

from demo.seed.seed import (
    PRODUCTS,
    TASK_TITLE,
    card_value,
    demo_people,
    seeded_card_titles,
    seeded_person_names,
)


def test_person_names_do_not_repeat_the_demo_badge() -> None:
    names = seeded_person_names()
    assert names
    assert all("(DEMO)" not in name for name in names)
    assert all("(DEMO)" not in name for name, _phone, _stage in demo_people())


def test_card_and_task_titles_do_not_repeat_the_demo_badge() -> None:
    assert seeded_card_titles() == frozenset(PRODUCTS)
    assert all("(DEMO)" not in title for title in seeded_card_titles())
    assert "(DEMO)" not in TASK_TITLE


def test_new_column_cards_have_an_invented_price() -> None:
    rng = random.Random(2026)
    prices = [card_value(rng) for _name, _phone, stage in demo_people() if stage == "new"]
    assert len(prices) == 12
    assert all(price > 0 for price in prices)
