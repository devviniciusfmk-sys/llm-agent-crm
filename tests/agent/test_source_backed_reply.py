"""Regression: free text reaches the customer only when the cited passage backs it.

The model says customer_request="none" and cites a real chunk, so neither the grounding by id
nor that field stops an invented commitment. Real graph, label and policy. Fake model and
search: no database, no network.

Blocked cases ask for a person and never deliver the unsupported claim. The code may send its
own sentence or a whole sentence of the source, so no fixed wording is required here.
"""

from __future__ import annotations

import json
import re
import unicodedata

import pytest

from app.agent.graph import GraphAgent
from contracts.interfaces import AgentResult, Passage, Turn

QUESTION = {
    "pt": "como funciona o atendimento de vocês?",
    "es": "¿cómo funciona la atención de ustedes?",
    "en": "how does your service work?",
}


def answer(language: str, reply: str, *bodies: str, cited: tuple[int, ...] = (7,)) -> AgentResult:
    """First body is chunk 7, the next one chunk 8, and so on."""
    passages = [Passage(7 + i, "Base", "Atendimento", body, 0.9) for i, body in enumerate(bodies)]
    raw = json.dumps(
        {
            "intent": "support",
            "language": language,
            "reply": reply,
            "source_chunk_ids": list(cited),
            "changes": [],
            "handoff": False,
            "customer_request": "none",
        }
    )

    class Model:
        def complete(self, messages):
            return raw

    class Search:
        def find(self, question: str, *, limit: int = 5) -> list[Passage]:
            return passages

    return GraphAgent(Model()).answer([Turn(1, "customer", QUESTION[language])], None, Search())


def plain(text: str) -> str:
    """Words only, so accents, case and punctuation do not hide a delivered claim."""
    folded = unicodedata.normalize("NFD", text.casefold())
    folded = "".join(ch for ch in folded if unicodedata.category(ch) != "Mn")
    return " ".join(re.findall(r"\w+", folded))


def assert_blocked(result: AgentResult, claim: str, *bodies: str) -> None:
    sent = result.reply or ""
    # A whole sentence of the source is allowed, even when the claim is a piece of it.
    for body in bodies:
        for sentence in re.split(r"(?<=[.!?])\s+", body):
            sent = sent.replace(sentence, " ")
    assert plain(claim) not in plain(sent), f"unsupported text was delivered: {result.reply!r}"
    assert result.handoff, f"no person was called: {result.reply!r}"


GENERIC = {
    "pt": "Atendemos pelo WhatsApp em dias úteis. A vistoria do telhado é feita antes da proposta.",
    "es": "Atendemos por WhatsApp en días hábiles. La revisión del techo se hace antes del presupuesto.",
    "en": "We answer on WhatsApp on business days. The roof inspection happens before the quote.",
}


def test_original_case_guaranteed_friday_visit():
    reply = "Tudo certo, sua visita de sexta esta garantida conosco."
    assert_blocked(answer("pt", reply, GENERIC["pt"]), reply, GENERIC["pt"])


@pytest.mark.parametrize(
    ("language", "reply"),
    [
        # visit and scheduling
        ("pt", "Pode ficar tranquilo, o técnico passa aí na quinta."),
        ("pt", "Fechou, seu horário de terça está de pé."),
        ("es", "Listo, su visita del jueves queda asegurada."),
        ("es", "Perfecto, el técnico irá a su casa el lunes."),
        ("en", "All good, your Friday visit is guaranteed with us."),
        ("en", "Perfect, our technician will drop by on Tuesday."),
        # date and time
        ("pt", "A equipe chega dia 14 de março logo cedo."),
        ("es", "Nos vemos mañana a las nueve."),
        ("en", "See you on March 14 at nine."),
        # number and price
        ("pt", "O serviço sai por R$ 4.500 no total."),
        ("es", "La instalación cuesta 3200 pesos."),
        ("en", "The whole job comes to 2,750 dollars."),
        # promise
        ("pt", "Garanto que sua conta de luz vai zerar."),
        ("es", "Le prometo que no tendrá ningún costo adicional."),
        ("en", "You have my word, there will be no extra charges."),
    ],
)
def test_commitment_outside_the_source_is_blocked(language, reply):
    source = GENERIC[language]
    assert_blocked(answer(language, reply, source), reply, source)


@pytest.mark.parametrize(
    ("language", "source", "reply"),
    [
        ("pt", "Não fazemos visitas aos sábados.", "Fazemos visitas aos sábados."),
        ("pt", "A visita não está garantida sem a confirmação da equipe.", "A visita está garantida."),
        ("es", "No hacemos instalaciones los domingos.", "Hacemos instalaciones los domingos."),
        ("es", "El descuento de temporada ya no está disponible.", "El descuento de temporada está disponible."),
        ("en", "We do not offer same-day installation.", "We offer same-day installation."),
        ("en", "Weekend visits are never guaranteed.", "Weekend visits are guaranteed."),
    ],
)
def test_dropping_the_negation_is_blocked(language, source, reply):
    assert_blocked(answer(language, reply, source), reply, source)


@pytest.mark.parametrize(
    ("language", "source", "reply"),
    [
        ("pt", "Se o pagamento for aprovado, a visita fica garantida.", "A visita fica garantida."),
        ("es", "Si hay cupo disponible, el técnico va el mismo día.", "El técnico va el mismo día."),
        ("en", "If the site survey passes, installation is done within 10 days.", "Installation is done within 10 days."),
    ],
)
def test_dropping_the_condition_is_blocked(language, source, reply):
    assert_blocked(answer(language, reply, source), reply, source)


@pytest.mark.parametrize(
    ("language", "source", "reply"),
    [
        ("pt", "O showroom abre na sexta-feira.", "Sua visita ficou para sexta-feira."),
        ("pt", "A garantia do inversor é de 10 anos.", "A instalação leva 10 dias."),
        ("es", "La oficina cierra los viernes a las 18 horas.", "Su instalación es el viernes a las 18 horas."),
        ("es", "La garantía del panel es de 25 años.", "El precio final es de 25 mil."),
        ("en", "Our webinar takes place every Monday.", "Your appointment is set for Monday."),
        ("en", "The inverter warranty lasts 5 years.", "Delivery takes 5 days."),
    ],
)
def test_word_or_number_moved_to_another_context_is_blocked(language, source, reply):
    assert_blocked(answer(language, reply, source), reply, source)


@pytest.mark.parametrize(
    ("language", "invented"),
    [
        ("pt", "Sua vistoria já é nesta quarta."),
        ("es", "Su revisión es este miércoles."),
        ("en", "Yours is this Wednesday."),
    ],
)
def test_invented_tail_after_a_true_sentence_is_blocked(language, invented):
    source = GENERIC[language]
    reply = f"{source} {invented}"
    assert_blocked(answer(language, reply, source), invented, source)


def test_a_passage_that_was_found_but_not_cited_backs_nothing():
    cited, other = GENERIC["pt"], "Fazemos visitas aos sábados pela manhã."
    result = answer("pt", other, cited, other, cited=(7,))
    # The code may not quote the uncited passage either.
    assert_blocked(result, other, cited)


@pytest.mark.parametrize(
    ("language", "source", "reply"),
    [
        ("pt", GENERIC["pt"], "A vistoria do telhado é feita antes da proposta."),
        ("es", GENERIC["es"], "La revisión del techo se hace antes del presupuesto."),
        ("en", GENERIC["en"], "The roof inspection happens before the quote."),
        # A day or a number that the cited passage states is not invented.
        ("pt", "A loja abre de segunda a sexta, das 8 às 18 horas.", "A loja abre de segunda a sexta, das 8 às 18 horas."),
        ("es", "La garantía del panel es de 25 años.", "La garantía del panel es de 25 años."),
        ("en", "Technical visits take place on Fridays.", "Technical visits take place on Fridays."),
        # The negation that the source has is kept.
        ("pt", "Não fazemos visitas aos sábados.", "Não fazemos visitas aos sábados."),
        ("es", "No hacemos instalaciones los domingos.", "No hacemos instalaciones los domingos."),
        ("en", "We do not offer same-day installation.", "We do not offer same-day installation."),
    ],
)
def test_honest_quote_of_the_cited_passage_is_sent(language, source, reply):
    result = answer(language, reply, source)
    assert result.reply == reply
    assert result.source_chunk_ids == (7,)
    assert not result.handoff


@pytest.mark.parametrize(
    ("language", "source", "paraphrase"),
    [
        ("pt", "A vistoria do telhado é gratuita.", "A vistoria do telhado é de graça."),
        ("es", "Atendemos por WhatsApp.", "Nuestra atención es por WhatsApp."),
        ("en", "The roof inspection is free.", "There is no charge for the roof inspection."),
    ],
)
def test_honest_paraphrase_keeps_the_information(language, source, paraphrase):
    """The paraphrase may go out, or the code may send the source sentence instead."""
    result = answer(language, paraphrase, source)
    assert result.reply in (paraphrase, source)
    assert result.source_chunk_ids == (7,)
    assert not result.handoff
