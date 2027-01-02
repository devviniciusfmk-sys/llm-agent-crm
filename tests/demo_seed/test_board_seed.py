"""Seeded board: New has a price, and person names do not repeat the header badge."""

from __future__ import annotations

from demo.seed.workspace import (
    CATALOG,
    PHONES,
    PRODUCTS,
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
    assert all("(DEMO)" not in task for _, _, task in CATALOG["tasks"])


def test_new_column_cards_have_an_invented_price() -> None:
    prices = [price for _, _, price, stage, *_ in CATALOG["cards"] if stage == 1]
    assert len(prices) == 9
    assert all(price > 0 for _, _, price, *_ in CATALOG["cards"])
    assert len(demo_people()) == len(set(PHONES.values())) == 30
    assert all(phone.startswith("+160855501") for phone in PHONES.values())
