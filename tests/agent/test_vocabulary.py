"""Recognize customer questions against the English product glossary."""

import pytest

from app.search.embed import cosine, embed
from app.search.text import to_tsquery_or


@pytest.mark.parametrize("term", ["microinversor", "microinversores"])
def test_multilingual_inverter_terms(term):
    question = embed(term)
    assert cosine(question, embed("microinverter")) > cosine(question, embed("financing"))


def test_english_glossary_terms_preserve_literal_words():
    assert to_tsquery_or("garantia dos painéis") == "garantia | warranty | painéis | panel"


def test_question_without_content_words():
    assert to_tsquery_or("  a de o  ") is None
