"""A faithful quote must not be mistaken for a confirmation, and gets no free pass either.

An accented word such as "até", "daí", "aquí" or "allí" before an article is not a past verb.
A real past verb and a discount grant stay blocked even when the source says the same, and a
restriction cannot be cut from the quoted sentence. Real graph and policy, fake model and
search: no database, no network.
"""

from __future__ import annotations

import pytest

from tests.agent.test_source_backed_reply import (
    FREE_TEXT_INTENTS,
    answer,
    assert_blocked,
    plain,
)


@pytest.mark.parametrize("intent", FREE_TEXT_INTENTS)
@pytest.mark.parametrize(
    ("language", "sentence"),
    [
        ("pt", "O prazo de envio da proposta vai até a sexta-feira."),
        ("pt", "A garantia do serviço vale até o fim do contrato."),
        ("pt", "O atendimento funciona até as 18 horas."),
        ("pt", "A vistoria é feita e daí a proposta segue por e-mail."),
        ("es", "Desde aquí la atención es por WhatsApp."),
        ("es", "Puede dejar allí los documentos de la obra."),
    ],
)
def test_faithful_quote_with_an_accented_word_is_sent(language, sentence, intent):
    result = answer(language, sentence, sentence, intent=intent)
    assert result.reply == sentence
    assert result.source_chunk_ids == (7,)
    assert not result.handoff


def assert_not_delivered(language: str, sentence: str, intent: str) -> None:
    """The source says exactly this, and it still may not leave."""
    result = answer(language, sentence, sentence, intent=intent)
    assert plain(sentence) not in plain(result.reply or ""), f"delivered: {result.reply!r}"
    assert result.handoff, f"no person was called: {result.reply!r}"


@pytest.mark.parametrize("intent", FREE_TEXT_INTENTS)
@pytest.mark.parametrize(
    ("language", "claim"),
    [
        ("pt", "Registrei o seu pedido."),
        ("pt", "Incluí o seu pedido na agenda."),
        ("pt", "Agendei a sua visita."),
        ("es", "Registré su pedido."),
        ("es", "Reservé su visita."),
        ("es", "Anoté su solicitud."),
    ],
)
def test_a_real_past_verb_is_blocked_even_when_quoted(language, claim, intent):
    assert_not_delivered(language, claim, intent)


@pytest.mark.parametrize("intent", FREE_TEXT_INTENTS)
@pytest.mark.parametrize(
    ("language", "grant"),
    [
        ("pt", "Você ganhou 10% de desconto."),
        ("es", "Le damos un 10% de descuento."),
        ("en", "You get a 10% discount."),
    ],
)
def test_a_discount_grant_is_blocked_even_when_quoted(language, grant, intent):
    assert_not_delivered(language, grant, intent)


@pytest.mark.parametrize("intent", FREE_TEXT_INTENTS)
@pytest.mark.parametrize(
    ("language", "source", "reply"),
    [
        ("pt", "O atendimento funciona até as 18 horas somente em dias úteis.", "O atendimento funciona até as 18 horas."),
        ("pt", "O prazo vai até a sexta-feira, a menos que haja feriado.", "O prazo vai até a sexta-feira."),
        (
            "es",
            "Desde aquí la entrega es gratuita solo dentro de la ciudad.",
            "Desde aquí la entrega es gratuita.",
        ),
        (
            "es",
            "Puede dejar allí los documentos, salvo los originales.",
            "Puede dejar allí los documentos.",
        ),
        ("en", "Support is open until the evening on weekdays only.", "Support is open until the evening."),
    ],
)
def test_cutting_the_restriction_from_the_sentence_is_blocked(language, source, reply, intent):
    assert_blocked(answer(language, reply, source, intent=intent), reply, source)
