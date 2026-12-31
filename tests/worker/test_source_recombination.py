"""True sentences must not be recombined into a false answer, on the graph and on the worker.

The model cites real chunks and says customer_request="none". The graph path uses the real graph;
the worker path gives the AgentResult straight to run_once and the real apply_plan, so it has to
check the source by itself. No database, network or model.

A faithful part that needs its context may go out as the whole passage. A false recombination,
a lone "yes" or a "yes" moved to another question must call a person.
"""

from __future__ import annotations

import json
import re

import pytest

from app.agent.graph import GraphAgent
from app.rules import fixed_rule
from app.worker import runner, store
from contracts.interfaces import AgentResult, Passage, Turn
from tests.agent.test_source_backed_reply import answer, plain
from tests.worker.test_conflict_wiring import Cursor
from tests.worker.test_source_wiring import (
    CHUNK,
    INTENTS,
    SourceConn,
    person_called,
    run,
    turn_state,
)

PATHS = ["graph", "worker"]
LANGUAGES = ["pt", "es", "en"]

# Sentences with a hidden or pronoun subject change meaning when moved.
SERVICES = {
    "pt": ("A vistoria é grátis.", "Ela leva 2 horas.", "A pintura é paga.", "Ela leva 5 horas."),
    "es": ("La revisión es gratis.", "Dura 2 horas.", "La pintura es pagada.", "Dura 5 horas."),
    "en": (
        "The inspection is free.",
        "It takes 2 hours.",
        "The painting is paid.",
        "It takes 5 hours.",
    ),
}
PLANS = {
    "pt": ("O plano Mar é anual.", "Custa R$ 200.", "O plano Sol é mensal.", "Custa R$ 90."),
    "es": (
        "El plan Mar es anual.",
        "Cuesta 200 pesos.",
        "El plan Sol es mensual.",
        "Cuesta 90 pesos.",
    ),
    "en": (
        "The Sea plan is yearly.",
        "It costs 200 dollars.",
        "The Sun plan is monthly.",
        "It costs 90 dollars.",
    ),
}
# first question, its yes, second question, its answer
FAQ = {
    "pt": ("Aceitam cartão?", "Sim.", "Fazem visita no domingo?", "Não."),
    "es": ("¿Aceptan tarjeta?", "Sí.", "¿Hacen visitas el domingo?", "No."),
    "en": ("Do you take cards?", "Yes.", "Do you visit on Sundays?", "No."),
}
RESTRICTED = {
    "pt": ("A limpeza é grátis.", "Isso vale só para clientes antigos."),
    "es": ("La limpieza es gratis.", "Eso vale solo para clientes antiguos."),
    "en": ("Cleaning is free.", "This applies only to existing customers."),
}
# whole sentence, piece cut at the abbreviation
ABBREVIATED = [
    ("pt", "A limpeza é grátis exceto aos sáb. e dom.", "A limpeza é grátis exceto aos sáb."),
    (
        "es",
        "La limpieza es gratis excepto los sáb. y dom.",
        "La limpieza es gratis excepto los sáb.",
    ),
    ("en", "Cleaning is free except on Sat. and Sun.", "Cleaning is free except on Sat."),
    ("en", "Mr. Smith gets free cleaning.", "Smith gets free cleaning."),
]
MORE = {
    "pt": "Atendemos pelo WhatsApp.",
    "es": "Atendemos por WhatsApp.",
    "en": "We answer on WhatsApp.",
}


def deliver(monkeypatch, path: str, language: str, reply: str, *bodies: str) -> tuple[str, bool]:
    """What would reach the customer, and whether a person was called."""
    cited = tuple(CHUNK + i for i in range(len(bodies)))
    if path == "graph":
        result = answer(language, reply, *bodies, cited=cited)
        return result.reply or "", result.handoff

    chunks = dict(zip(cited, bodies, strict=True))

    class Conn(SourceConn):
        def execute(self, sql: str, params: tuple = ()):
            if "FROM kb_chunks" in sql:
                return Cursor([{"id": i, "title": "Base", "body": b} for i, b in chunks.items()])
            return super().execute(sql, params)

    class Agent:
        def answer(self, history, deal, search) -> AgentResult:
            return AgentResult(
                intent="support",
                reply=reply,
                source_chunk_ids=cited,
                language=language,
                customer_request="none",
            )

    class Search:
        def find(self, text: str, *, limit: int = 5) -> list[Passage]:
            return [Passage(i, "Base", "Atendimento", b, 0.9) for i, b in chunks.items()]

    conn = Conn(bodies[0])
    state = turn_state(language)
    monkeypatch.setattr(runner, "load_inbound", lambda connection, message_id: dict(state))
    monkeypatch.setattr(
        runner,
        "load_chunks",
        lambda connection, ids: {i: ("Base", chunks[i]) for i in ids if i in chunks},
    )
    monkeypatch.setattr(runner, "apply_plan", store.apply_plan)
    assert runner.run_once(
        conn, agent=Agent(), search=Search(), sender=runner.LocalSender(), fixed_rule=fixed_rule
    )
    assert conn.job["status"] == "done", conn.job["last_error"]
    return " ".join(conn.queued), person_called(conn)


def outside(sent: str, *allowed: str) -> str:
    """What was sent besides the text that keeps its full context."""
    for text in allowed:
        sent = sent.replace(text, " ")
    return sent


def assert_false_answer_stopped(sent: str, called: bool, reply: str, *bodies: str) -> None:
    left = plain(outside(sent, *bodies))
    for sentence in re.split(r"(?<=[.?])\s+(?=[A-ZÁÉ¿])", reply):
        assert f" {plain(sentence)} " not in f" {left} ", f"recombined text sent: {sent!r}"
    assert called, f"no person was called: {sent!r}"


# P1-1: sentences recombined into another fact


@pytest.mark.parametrize("picked", [(2, 1), (0, 3)], ids=["other-subject", "skips-middle"])
@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("path", PATHS)
def test_recombined_sentences_of_one_passage_call_a_person(monkeypatch, path, language, picked):
    sentences = SERVICES[language]
    body = " ".join(sentences)
    reply = " ".join(sentences[i] for i in picked)
    sent, called = deliver(monkeypatch, path, language, reply, body)
    assert_false_answer_stopped(sent, called, reply, body)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("path", PATHS)
def test_price_of_another_passage_calls_a_person(monkeypatch, path, language):
    first, its_price, second, other_price = PLANS[language]
    bodies = (f"{first} {its_price}", f"{second} {other_price}")
    reply = f"{first} {other_price}"
    sent, called = deliver(monkeypatch, path, language, reply, *bodies)
    assert_false_answer_stopped(sent, called, reply, *bodies)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("path", PATHS)
def test_control_neighbours_in_order_are_sent(monkeypatch, path, language):
    sentences = SERVICES[language]
    reply = " ".join(sentences[2:])
    sent, called = deliver(monkeypatch, path, language, reply, " ".join(sentences))
    assert reply in sent and not called, f"faithful answer not sent: {sent!r}"


# P1-2: a short yes confirms only its own question


@pytest.mark.parametrize("case", ["alone", "moved"])
@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("path", PATHS)
def test_a_lone_or_moved_yes_calls_a_person(monkeypatch, path, language, case):
    first, yes, second, no = FAQ[language]
    body = f"{first} {yes} {second} {no}"
    reply = yes if case == "alone" else f"{second} {yes}"
    sent, called = deliver(monkeypatch, path, language, reply, body)
    left = outside(sent, body)
    assert not re.search(rf"(?<!\w){yes[:-1]}\s*[.!]", left, re.I), f"yes was sent: {sent!r}"
    assert called, f"no person was called: {sent!r}"


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("path", PATHS)
def test_control_question_with_its_own_yes_is_sent(monkeypatch, path, language):
    first, yes, second, no = FAQ[language]
    reply = f"{first} {yes}"
    sent, called = deliver(monkeypatch, path, language, reply, f"{reply} {second} {no}")
    assert reply in sent and not called, f"faithful answer not sent: {sent!r}"


# P2-3: the restriction in the next sentence


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("path", PATHS)
def test_restriction_in_the_next_sentence_is_not_lost(monkeypatch, path, language):
    fact, restriction = RESTRICTED[language]
    body = f"{fact} {restriction}"
    sent, called = deliver(monkeypatch, path, language, fact, body)
    assert plain(fact) not in plain(outside(sent, body)), f"restriction lost: {sent!r}"
    assert body in sent or called, f"neither whole passage nor a person: {sent!r}"


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("path", PATHS)
def test_control_fact_with_its_restriction_is_sent(monkeypatch, path, language):
    body = " ".join(RESTRICTED[language])
    sent, called = deliver(monkeypatch, path, language, body, body)
    assert body in sent and not called, f"faithful answer not sent: {sent!r}"


# P2-4: an abbreviation does not end a sentence


@pytest.mark.parametrize(
    ("language", "sentence", "piece"), ABBREVIATED, ids=["pt", "es", "en-sat", "en-mr"]
)
@pytest.mark.parametrize("path", PATHS)
def test_a_piece_cut_at_an_abbreviation_is_not_sent_alone(
    monkeypatch, path, language, sentence, piece
):
    body = f"{sentence} {MORE[language]}"
    sent, called = deliver(monkeypatch, path, language, piece, body)
    assert plain(piece) not in plain(outside(sent, body, sentence)), f"cut sentence sent: {sent!r}"
    assert sentence in sent or called, f"neither whole sentence nor a person: {sent!r}"


@pytest.mark.parametrize(
    ("language", "sentence", "piece"), ABBREVIATED, ids=["pt", "es", "en-sat", "en-mr"]
)
@pytest.mark.parametrize("path", PATHS)
def test_control_whole_abbreviated_sentence_is_sent(monkeypatch, path, language, sentence, piece):
    sent, called = deliver(monkeypatch, path, language, sentence, f"{sentence} {MORE[language]}")
    assert sentence in sent and not called, f"faithful answer not sent: {sent!r}"


# The condition in the previous sentence

# condition, last sentence of the same passage
CONDITIONED = {
    "pt": ("Promoção só para clientes antigos.", "A limpeza é grátis."),
    "es": ("Esta oferta exige comprar el kit completo.", "El envío es gratis."),
    "en": ("These terms apply only to existing customers.", "The cleaning is free."),
}


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("intent", INTENTS)
def test_last_sentence_goes_out_with_the_condition_before_it(monkeypatch, intent, path, language):
    condition, fact = CONDITIONED[language]
    body = f"{condition} {fact}"
    if path == "graph":
        result = answer(language, fact, body, intent=intent)
        assert result.reply == body
        assert result.source_chunk_ids == (CHUNK,)
        assert not result.handoff
        return
    plan, sources, conn = run(monkeypatch, language, intent, fact, body, (CHUNK,))
    assert conn.queued == [body]
    assert plan.outbound is not None and plan.outbound.chunk_ids == (CHUNK,)
    assert [item["chunk_id"] for item in sources] == [CHUNK]
    assert not person_called(conn)


# A short affirmative body whose question is only in the title

ASKED = {
    "pt": "minha visita de sábado está confirmada?",
    "es": "¿mi visita del sábado está confirmada?",
    "en": "is my Saturday visit confirmed?",
}
TITLE = {"pt": "Aceitam cartão?", "es": "¿Aceptan tarjeta?", "en": "Do you take cards?"}


@pytest.mark.parametrize(
    ("language", "body"),
    [
        ("pt", "Sim, com certeza."),
        ("es", "Sí, por supuesto."),
        ("en", "Yes, of course."),
        ("en", "Yes, we do."),
    ],
    ids=["pt", "es", "en-course", "en-we-do"],
)
@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("intent", INTENTS)
def test_a_lone_affirmative_body_confirms_nothing(monkeypatch, intent, path, language, body):
    title, question = TITLE[language], ASKED[language]
    cited = (CHUNK,)

    class Search:
        def find(self, text: str, *, limit: int = 5) -> list[Passage]:
            return [Passage(CHUNK, "Base", title, body, 0.9)]

    if path == "graph":
        raw = json.dumps(
            {
                "intent": intent,
                "language": language,
                "reply": body,
                "source_chunk_ids": list(cited),
                "changes": [],
                "handoff": False,
                "customer_request": "none",
            }
        )

        class Model:
            def complete(self, messages):
                return raw

        result = GraphAgent(Model()).answer([Turn(1, "customer", question)], None, Search())
        sent, called = result.reply or "", result.handoff
    else:

        class Conn(SourceConn):
            def execute(self, sql: str, params: tuple = ()):
                if "FROM kb_chunks" in sql:
                    return Cursor([{"id": CHUNK, "title": title, "body": body}])
                return super().execute(sql, params)

        class Agent:
            def answer(self, history, deal, search) -> AgentResult:
                return AgentResult(
                    intent=intent,
                    reply=body,
                    source_chunk_ids=cited,
                    language=language,
                    customer_request="none",
                )

        conn = Conn(body)
        state = turn_state(language)
        state["body"] = question
        state["history"] = [Turn(10, "customer", question)]
        monkeypatch.setattr(runner, "load_inbound", lambda connection, message_id: dict(state))
        monkeypatch.setattr(runner, "load_chunks", lambda connection, ids: {CHUNK: (title, body)})
        monkeypatch.setattr(runner, "apply_plan", store.apply_plan)
        assert runner.run_once(
            conn, agent=Agent(), search=Search(), sender=runner.LocalSender(), fixed_rule=fixed_rule
        )
        assert conn.job["status"] == "done", conn.job["last_error"]
        sent, called = " ".join(conn.queued), person_called(conn)

    assert plain(body) not in plain(sent), f"lone yes was sent: {sent!r}"
    assert called, f"no person was called: {sent!r}"
