"""What the worker plans to send for an AgentResult that cites a real chunk.

run_once and apply_plan run for real. No database, network or model: the connection and the
chunk load are doubles, and the agent returns the AgentResult directly. So whatever stops an
unsupported fact here has to sit on the worker path, between the agent and the queued message.

No wording is required from the worker. A blocked turn must not queue the invented fact and
must reach a person by what apply_plan really does: the chat moves to a person, or a message is
queued with the handoff mark. A plan that only sets handoff_after_send, with nothing to send,
calls nobody.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, datetime

import pytest

from app.rules import fixed_rule
from app.worker import runner, store
from app.worker.policy import HANDOFF_MARK, MessageSnap, Plan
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
    """The same one-job double, plus the writes apply_plan makes. They are only recorded."""

    def __init__(self, body: str, *, gone: bool = False) -> None:
        super().__init__(None)
        self.body = body
        self.gone = gone
        self.human = False
        self.queued: list[str] = []
        self.marks: list[str | None] = []

    def execute(self, sql: str, params: tuple = ()):
        text = " ".join(sql.split())
        if "FROM kb_chunks" in sql:
            rows = [] if self.gone else [{"id": CHUNK, "title": "Base", "body": self.body}]
            return Cursor(rows)
        if text.startswith("UPDATE conversations SET mode = 'human'"):
            self.human = True
            return Cursor([])
        if "FROM deals" in text:
            return Cursor([])
        if text.startswith("SELECT id FROM stages WHERE key = 'new'"):
            return Cursor([{"id": 1}])
        if text.startswith("INSERT INTO deals"):
            return Cursor([{"id": 1, "version": 1, "stage_id": 1}])
        if text.startswith("INSERT INTO deal_events"):
            return Cursor([])
        if text.startswith("INSERT INTO messages"):
            self.queued.append(params[1])
            return Cursor([{"id": 11}])
        if text.startswith("INSERT INTO jobs"):
            self.marks.append(params[1])
            return Cursor([])
        if text.startswith("UPDATE jobs SET status = 'done'"):
            self.job.update(status="done", locked_at=None, last_error=params[0])
            done = Cursor([])
            done.rowcount = 1
            return done
        return super().execute(sql, params)


def person_called(conn: SourceConn) -> bool:
    return conn.human or any((mark or "").startswith(HANDOFF_MARK) for mark in conn.marks)


def plain(text: str) -> str:
    folded = unicodedata.normalize("NFD", text.casefold())
    folded = "".join(ch for ch in folded if unicodedata.category(ch) != "Mn")
    return " ".join(re.findall(r"\w+", folded))


def turn_state(language: str) -> dict:
    question = QUESTION[language]
    return {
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


def run(
    monkeypatch,
    language: str,
    intent: str,
    reply: str,
    source: str,
    cited: tuple[int, ...],
    *,
    gone: bool = False,
):
    """gone: the search found the chunk, and it no longer exists when the worker writes."""
    conn = SourceConn(source, gone=gone)
    applied = []
    state = turn_state(language)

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
        return {i: ("Base", source) for i in chunk_ids if i == CHUNK and not gone}

    def apply_plan(connection, job, fresh, plan, sources, *, language=None):
        applied.append((plan, sources))
        store.apply_plan(connection, job, fresh, plan, sources, language=language)

    monkeypatch.setattr(runner, "load_inbound", lambda connection, message_id: dict(state))
    monkeypatch.setattr(runner, "load_chunks", load_chunks)
    monkeypatch.setattr(runner, "apply_plan", apply_plan)
    assert runner.run_once(
        conn, agent=Agent(), search=Search(), sender=runner.LocalSender(), fixed_rule=fixed_rule
    )
    assert conn.job["status"] == "done", conn.job["last_error"]
    assert len(applied) == 1
    plan, sources = applied[0]
    return plan, sources, conn


def assert_stopped(plan, conn: SourceConn, claim: str, part: str, source: str) -> None:
    sent = " ".join(conn.queued)
    # A whole source sentence may be quoted by the code.
    left = sent
    for sentence in re.split(r"(?<=[.!?])\s+", source):
        left = left.replace(sentence, " ")
    assert plain(claim) not in plain(left), f"invented fact would be sent: {sent!r}"
    assert f" {plain(part)} " not in f" {plain(left)} ", f"invented part would be sent: {sent!r}"
    assert plan.proposals == () and plan.task is None
    assert person_called(conn), "no person was called"


@pytest.mark.parametrize("intent", INTENTS)
@pytest.mark.parametrize("language", LANGUAGES)
def test_guaranteed_visit_without_support_is_stopped(monkeypatch, language, intent):
    reply, part = INVENTED[language]
    source = PLAIN_SOURCE[language]
    plan, _, conn = run(monkeypatch, language, intent, reply, source, (CHUNK,))
    assert_stopped(plan, conn, reply, part, source)


@pytest.mark.parametrize("intent", INTENTS)
@pytest.mark.parametrize("language", LANGUAGES)
def test_a_question_in_the_source_confirms_nothing(monkeypatch, language, intent):
    reply, part = ASSERTED[language]
    source = ASKING_SOURCE[language]
    plan, _, conn = run(monkeypatch, language, intent, reply, source, (CHUNK,))
    assert_stopped(plan, conn, reply, part, source)


@pytest.mark.parametrize("intent", INTENTS)
@pytest.mark.parametrize("language", LANGUAGES)
def test_free_text_with_no_citation_is_stopped(monkeypatch, language, intent):
    reply, part = INVENTED[language]
    source = PLAIN_SOURCE[language]
    plan, sources, conn = run(monkeypatch, language, intent, reply, source, ())
    assert_stopped(plan, conn, reply, part, source)
    assert sources == []


@pytest.mark.parametrize("intent", INTENTS)
@pytest.mark.parametrize("language", LANGUAGES)
def test_honest_quote_of_the_cited_source_is_planned(monkeypatch, language, intent):
    source = PLAIN_SOURCE[language]
    quote = source.split(". ")[1]
    plan, sources, conn = run(monkeypatch, language, intent, quote, source, (CHUNK,))
    assert conn.queued == [source]
    assert not person_called(conn)
    assert plan.outbound is not None
    assert plan.outbound.body == source
    assert plan.outbound.chunk_ids == (CHUNK,)
    assert [item["chunk_id"] for item in sources] == [CHUNK]
    assert not plan.mode_human and not plan.handoff_after_send and not plan.compose_after_save


# (source, reply that changes what it says, the part that must not leave)
CHANGED_FACTS = {
    "price": {
        "pt": (PLAIN_SOURCE["pt"], "O serviço sai por R$ 4.500 no total.", "4.500"),
        "es": (PLAIN_SOURCE["es"], "La instalación cuesta 3200 pesos.", "3200"),
        "en": (PLAIN_SOURCE["en"], "The whole job comes to 2,750 dollars.", "2,750"),
    },
    "negation": {
        "pt": ("Não fazemos visitas aos sábados.", "Fazemos visitas aos sábados.", None),
        "es": ("No hacemos instalaciones los domingos.", "Hacemos instalaciones los domingos.", None),
        "en": ("We do not offer same-day installation.", "We offer same-day installation.", None),
    },
    "condition": {
        "pt": ("Se o pagamento for aprovado, a visita fica garantida.", "A visita fica garantida.", None),
        "es": ("Si hay cupo disponible, el técnico va el mismo día.", "El técnico va el mismo día.", None),
        "en": (
            "If the site survey passes, installation is done within 10 days.",
            "Installation is done within 10 days.",
            None,
        ),
    },
    "swap": {
        "pt": ("A vistoria é grátis. A instalação é paga.", "A instalação é grátis.", "grátis"),
        "es": ("La revisión es gratuita. La instalación es de pago.", "La instalación es gratuita.", "gratuita"),
        "en": ("The inspection is free. The installation is paid.", "The installation is free.", "free"),
    },
}


@pytest.mark.parametrize("intent", INTENTS)
@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("change", list(CHANGED_FACTS))
def test_a_changed_fact_of_the_cited_source_is_stopped(monkeypatch, change, language, intent):
    source, reply, part = CHANGED_FACTS[change][language]
    plan, _, conn = run(monkeypatch, language, intent, reply, source, (CHUNK,))
    assert_stopped(plan, conn, reply, part or reply, source)


@pytest.mark.parametrize("intent", INTENTS)
@pytest.mark.parametrize("language", LANGUAGES)
def test_a_cited_chunk_gone_at_write_time_blocks_the_quote(monkeypatch, language, intent):
    source = PLAIN_SOURCE[language]
    quote = source.split(". ")[1]
    _plan, sources, conn = run(monkeypatch, language, intent, quote, source, (CHUNK,), gone=True)
    # With no chunk there is nothing to quote: not the reply and not the passage from the search.
    assert plain(quote) not in plain(" ".join(conn.queued)), f"sent without a source: {conn.queued!r}"
    assert sources == []
    assert person_called(conn), "no person was called"


def test_a_handoff_mark_with_nothing_to_send_calls_nobody():
    """The check above reads what apply_plan did, so this empty plan does not pass it."""
    for plan, called in ((Plan(handoff_after_send=True), False), (Plan(mode_human=True), True)):
        conn = SourceConn("")
        conn.job.update(status="running")
        store.apply_plan(conn, dict(conn.job), turn_state("pt"), plan, [])
        assert person_called(conn) is called
