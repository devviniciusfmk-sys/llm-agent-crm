from __future__ import annotations

from app.search.embed import DIM, cosine, embed
from app.search.rank import fuse


def test_embed_is_a_unit_vector() -> None:
    vector = embed("garantia dos painéis por 25 anos")
    assert len(vector) == DIM
    norm = sum(value * value for value in vector) ** 0.5
    assert abs(norm - 1.0) < 1e-6


def test_embed_puts_a_gloss_nearer_than_another_topic() -> None:
    question = embed("microinverter warranty of 15 years")
    same = embed("O microinversor tem garantia de 15 anos.")
    other = embed("entrada mínima de 72 parcelas no financiamento residencial")
    assert cosine(question, same) > cosine(question, other)


def test_fuse_breaks_ties_by_chunk_id() -> None:
    ranked = fuse([2], [1])
    assert [chunk_id for chunk_id, _score in ranked] == [1, 2]


def test_fuse_drops_a_lone_hit_past_rank_eight() -> None:
    ranked = fuse(list(range(1, 30)), [])
    ids = [chunk_id for chunk_id, _score in ranked]
    assert 1 in ids
    assert 9 not in ids
    assert len(ids) == 8


def test_blank_question_has_no_text_query() -> None:
    from app.search.text import to_tsquery_or

    assert to_tsquery_or("  a de o  ") is None
