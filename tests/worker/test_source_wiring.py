"""What the worker plans to send for an AgentResult that cites a real chunk.

run_once runs for real up to apply_plan. No database, network or model: the connection and the
chunk load are doubles, and the agent returns the AgentResult directly. So whatever stops an
unsupported fact here has to sit on the worker path, between the agent and apply_plan.

No wording is required from the worker. A blocked turn must not carry the invented fact and
must reach a person, by any of the plan's ways of doing that.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, datetime

import pytest

from app.rules import fixed_rule
from app.worker import runner
from app.worker.policy import MessageSnap
from contracts.interfaces import AgentResult, Passage, Turn
from tests.worker.test_conflict_wiring import Conn, Cursor

CHUNK = 7
LANGUAGES = ["pt", "es", "en"]
INTENTS = ["support", "sales_interest", "other"]
QUESTION = {
    "pt": "como funciona o atendimento de vocês?",
    "es": "¿cómo funciona la atención de ustedes?",
    "en": "how does your service work?",
}
PLAIN_SOURCE = {
    "pt": "Atendemos pelo WhatsApp em dias úteis. A vistoria do telhado é feita antes da proposta.",
    "es": "Atendemos por WhatsApp en días hábiles. La revisión del techo se hace antes del presupuesto.",
    "en": "We answer on WhatsApp on business days. The roof inspection happens before the quote.",
}
INVENTED = {
    "pt": ("Tudo certo, sua visita de sexta esta garantida conosco.", "sexta"),
    "es": ("Listo, su visita del viernes está garantizada con nosotros.", "viernes"),
    "en": ("All good, your Friday visit is guaranteed with us.", "Friday"),
}
# The source only asks. It does not confirm any visit.
ASKING_SOURCE = {
    "pt": "Sua visita de sexta está garantida? Somente a equipe pode confirmar.",
    "es": "¿Su visita del viernes está garantizada? Solo el equipo puede confirmarlo.",
    "en": "Is your Friday visit guaranteed? Only the team can confirm it.",
}
ASSERTED = {
    "pt": ("Sua visita de sexta está garantida.", "garantida"),
    "es": ("Su visita del viernes está garantizada.", "garantizada"),
    "en": ("Your Friday visit is guaranteed.", "guaranteed"),
}


class SourceConn(Conn):
    """The same one-job double, also able to answer a direct chunk query."""

    def __init__(self, body: str) -> None:
        super().__init__(None)
        self.body = body

    def execute(self, sql: str, params: tuple = ()):
        if "FROM kb_chunks" in sql:
            return Cursor([{"id": CHUNK, "title": "Base", "body": self.body}])
        return super().execute(sql, params)


def plain(text: str) -> str:
    folded = unicodedata.normalize("NFD", text.casefold())
    folded = "".join(ch for ch in folded if unicodedata.category(ch) != "Mn")
    return " ".join(re.findall(r"\w+", folded))


def run(monkeypatch, language: str, intent: str, reply: str, source: str, cited: tuple[int, ...]):
    conn = SourceConn(source)
    applied = []
    question = QUESTION[language]
    state = {
        "message_id": 10,
        "body": question,
        "direction": "in",
        "author": "customer",
        "conversation_id": 1,
        "contact_id": 1,
        "mode": "agent",
        "last_inbound_at": datetime.now(UTC),
        "opted_out": False,
        "messages": {10: MessageSnap(10, 1, "in", "customer", question)},
        "stages": {},
        "open_deal": None,
        "history": [Turn(10, "customer", question)],
        "deal_view": None,
    }

    class Agent:
        def answer(self, history, deal, search) -> AgentResult:
            return AgentResult(
                intent=intent,
                reply=reply,
                source_chunk_ids=cited,
                language=language,
                customer_request="none",
            )

    class Search:
        def find(self, text: str, *, limit: int = 5) -> list[Passage]:
            return [Passage(CHUNK, "Base", "Atendimento", source, 0.9)]

    def load_chunks(connection, chunk_ids):
        return {i: ("Base", source) for i in chunk_ids if i == CHUNK}

    def apply_plan(connection, job, fresh, plan, sources, *, language=None):
        applied.append((plan, sources))
        connection.job.update(status="done", locked_at=None, last_error=None)

    monkeypatch.setattr(runner, "load_inbound", lambda connection, message_id: dict(state))
    monkeypatch.setattr(runner, "load_chunks", load_chunks)
    monkeypatch.setattr(runner, "apply_plan", apply_plan)
    assert runner.run_once(
        conn, agent=Agent(), search=Search(), sender=runner.LocalSender(), fixed_rule=fixed_rule
    )
    assert conn.job["status"] == "done", conn.job["last_error"]
    assert len(applied) == 1
    return applied[0]


def assert_stopped(plan, claim: str, part: str, source: str) -> None:
    sent = "" if plan.outbound is None else plan.outbound.body
    # A whole source sentence may be quoted by the code.
    left = sent
    for sentence in re.split(r"(?<=[.!?])\s+", source):
        left = left.replace(sentence, " ")
    assert plain(claim) not in plain(left), f"invented fact would be sent: {sent!r}"
    assert f" {plain(part)} " not in f" {plain(left)} ", f"invented part would be sent: {sent!r}"
    assert plan.proposals == () and plan.task is None
    # With nothing to save, compose_after_save also ends with the handoff sentence and a person.
    assert plan.mode_human or plan.handoff_after_send or plan.compose_after_save, "no person was called"


@pytest.mark.parametrize("intent", INTENTS)
@pytest.mark.parametrize("language", LANGUAGES)
def test_guaranteed_visit_without_support_is_stopped(monkeypatch, language, intent):
    reply, part = INVENTED[language]
    source = PLAIN_SOURCE[language]
    plan, _ = run(monkeypatch, language, intent, reply, source, (CHUNK,))
    assert_stopped(plan, reply, part, source)


@pytest.mark.parametrize("intent", INTENTS)
@pytest.mark.parametrize("language", LANGUAGES)
def test_a_question_in_the_source_confirms_nothing(monkeypatch, language, intent):
    reply, part = ASSERTED[language]
    source = ASKING_SOURCE[language]
    plan, _ = run(monkeypatch, language, intent, reply, source, (CHUNK,))
    assert_stopped(plan, reply, part, source)


@pytest.mark.parametrize("intent", INTENTS)
@pytest.mark.parametrize("language", LANGUAGES)
def test_free_text_with_no_citation_is_stopped(monkeypatch, language, intent):
    reply, part = INVENTED[language]
    source = PLAIN_SOURCE[language]
    plan, sources = run(monkeypatch, language, intent, reply, source, ())
    assert_stopped(plan, reply, part, source)
    assert sources == []


@pytest.mark.parametrize("intent", INTENTS)
@pytest.mark.parametrize("language", LANGUAGES)
def test_honest_quote_of_the_cited_source_is_planned(monkeypatch, language, intent):
    source = PLAIN_SOURCE[language]
    quote = source.split(". ")[1]
    plan, sources = run(monkeypatch, language, intent, quote, source, (CHUNK,))
    assert plan.outbound is not None
    assert plan.outbound.body == quote
    assert plan.outbound.chunk_ids == (CHUNK,)
    assert [item["chunk_id"] for item in sources] == [CHUNK]
    assert not plan.mode_human and not plan.handoff_after_send and not plan.compose_after_save
