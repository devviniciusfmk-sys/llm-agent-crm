"""Queue behaviour against the v1.1 schema. Skips without TEST_DATABASE_URL."""
from __future__ import annotations

from datetime import timedelta

from app.worker.policy import Settings
from app.worker.runner import LocalSender, run_once
from app.worker.store import connect
from contracts.interfaces import AgentResult, AgentUnavailable, ProposedChange

SETTINGS = Settings(backoff_base_seconds=0, max_attempts=3, stuck_after=timedelta(minutes=2))


class Scripted:
    def __init__(self, results):
        self.results = list(results)
        self.calls = 0

    def answer(self, history, deal, search):
        self.calls += 1
        item = self.results.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class EmptySearch:
    def find(self, question: str, *, limit: int = 5):
        return []


def _rule(text: str):
    if text == "parar":
        return "opt_out"
    if text == "atendente":
        return "human_handoff"
    return None


def _seed(
    conn,
    body: str,
    *,
    mode: str = "agent",
    opted: bool = False,
    inbound_age: timedelta = timedelta(0),
    phone: str = "+5511999990001",
):
    contact = conn.execute(
        """
        INSERT INTO contacts (phone, name, opted_out_at)
        VALUES (%s, 'Avery', CASE WHEN %s THEN clock_timestamp() ELSE NULL END)
        RETURNING id
        """,
        (phone, opted),
    ).fetchone()
    conversation = conn.execute(
        """
        INSERT INTO conversations (contact_id, mode, last_inbound_at)
        VALUES (%s, %s, clock_timestamp() - %s)
        RETURNING id
        """,
        (contact["id"], mode, inbound_age),
    ).fetchone()
    message = conn.execute(
        """
        INSERT INTO messages (conversation_id, direction, author, body, status)
        VALUES (%s, 'in', 'customer', %s, 'received')
        RETURNING id
        """,
        (conversation["id"], body),
    ).fetchone()
    job = conn.execute(
        """
        INSERT INTO jobs (kind, message_id)
        VALUES ('process_inbound', %s)
        RETURNING id
        """,
        (message["id"],),
    ).fetchone()
    return contact["id"], conversation["id"], message["id"], job["id"]


def _chunk(conn, body: str) -> int:
    zeros = "[" + ",".join(["0"] * 384) + "]"
    document = conn.execute(
        """
        INSERT INTO kb_documents (slug, title, lang, version)
        VALUES ('warranty', 'Warranty', 'pt', 1)
        RETURNING id
        """
    ).fetchone()
    row = conn.execute(
        """
        INSERT INTO kb_chunks (document_id, ordinal, heading, body, embedding)
        VALUES (%s, 1, 'Term', %s, %s::vector)
        RETURNING id
        """,
        (document["id"], body, zeros),
    ).fetchone()
    return row["id"]


def _run(conn, agent, sender=None, rule=_rule, search=None):
    return run_once(
        conn,
        agent=agent,
        search=search or EmptySearch(),
        sender=sender or LocalSender(),
        fixed_rule=rule,
        settings=SETTINGS,
    )


def test_a_new_customer_quote_opens_a_card_and_confirms_with_real_search(database_url):
    """Both quote wordings, the real index, and the text the customer receives."""
    import json

    import psycopg

    from app.agent.graph import DONT_KNOW, GraphAgent
    from app.search import create_search
    from app.search.corpus import load_documents
    from app.search.index import sync
    from demo.seed.fake_llm import decide

    class _Model:
        def complete(self, messages):
            payload = json.loads(messages[-1]["content"])
            return json.dumps(decide(payload), ensure_ascii=False)

    ack = "Anotei o pedido e deixei a sugestão para uma pessoa confirmar."
    house = "Quero um orçamento para a minha casa."
    solar = "Quero um orçamento para instalar painéis solares na minha casa."
    phrases = (("+5511988880001", house), ("+5511988880002", solar))
    with psycopg.connect(database_url) as raw:
        sync(raw, load_documents())
        raw.commit()
    search = create_search(database_url)
    found = search.find(solar)
    assert found
    assert any("warranty" in hit.body.lower() for hit in found)
    with connect(database_url) as conn:
        for phone, body in phrases:
            _seed(conn, body, phone=phone)
        conn.commit()
        agent = GraphAgent(_Model())
        worked = 0
        while _run(conn, agent, search=search):
            worked += 1
            assert worked <= 4
        assert worked == 4
        for phone, body in phrases:
            deal = conn.execute(
                """
                SELECT s.key, s.name, c.mode
                FROM deals AS d
                JOIN stages AS s ON s.id = d.stage_id
                JOIN contacts AS ct ON ct.id = d.contact_id
                JOIN conversations AS c ON c.contact_id = ct.id
                WHERE ct.phone = %s
                """,
                (phone,),
            ).fetchone()
            assert (deal["key"], deal["name"], deal["mode"]) == ("new", "New", "agent")
            proposal = conn.execute(
                """
                SELECT p.action, p.status, p.evidence_quote
                FROM proposals AS p
                JOIN contacts AS ct ON ct.id = p.contact_id
                WHERE ct.phone = %s
                """,
                (phone,),
            ).fetchone()
            assert proposal["action"] == "move_stage"
            assert proposal["status"] == "pending"
            assert proposal["evidence_quote"] == body
            outbound = conn.execute(
                """
                SELECT m.body, m.status
                FROM messages AS m
                JOIN conversations AS c ON c.id = m.conversation_id
                JOIN contacts AS ct ON ct.id = c.contact_id
                WHERE ct.phone = %s AND m.direction = 'out'
                """,
                (phone,),
            ).fetchone()
            assert outbound["status"] == "sent"
            assert outbound["body"] == ack
            assert DONT_KNOW["pt"] not in outbound["body"]
            assert "garantia" not in outbound["body"].lower()


def test_unsaved_suggestion_is_not_confirmed_and_a_person_takes_the_chat(database_url):
    """No card and support/other: the sent text, the proposal row and the mode come from the database."""
    import json

    from app.agent.graph import GraphAgent

    ack = "Anotei o pedido e deixei a sugestão para uma pessoa confirmar."
    handoff = "Vou chamar uma pessoa da equipe para cuidar disso."
    # The model is routed. The policy may confirm; the worker must not, unless it stores a proposal.
    routes = {
        "+5511977001001": ("preciso de suporte para uma proposta", "support", handoff, False),
        "+5511977001002": ("quero tratar outro assunto com uma proposta", "other", handoff, False),
        "+5511977001003": ("quero uma proposta para a minha casa", "sales_interest", ack, True),
    }

    class _Model:
        def complete(self, messages):
            payload = json.loads(messages[-1]["content"])
            body = payload["customer_message"]
            intent = next(item[1] for item in routes.values() if item[0] == body)
            turn = next(item for item in reversed(payload["history"]) if item["author"] == "customer")
            return json.dumps(
                {
                    "intent": intent,
                    "language": "pt",
                    "reply": None,
                    "customer_request": "none",
                    "changes": [
                        {
                            "action": "move_stage",
                            "stage_key": "proposal",
                            "evidence_message_id": turn["message_id"],
                            "evidence_quote": body,
                        }
                    ],
                },
                ensure_ascii=False,
            )

    with connect(database_url) as conn:
        for phone, (body, _intent, _expected, _saved) in routes.items():
            _seed(conn, body, phone=phone)
        conn.commit()
        worked = 0
        while _run(conn, GraphAgent(_Model())):
            worked += 1
            assert worked <= 6
        assert worked == 6
        for phone, (body, _intent, expected, saved) in routes.items():
            deals = conn.execute(
                """
                SELECT count(*) AS n
                FROM deals AS d
                JOIN contacts AS ct ON ct.id = d.contact_id
                WHERE ct.phone = %s
                """,
                (phone,),
            ).fetchone()["n"]
            proposals = conn.execute(
                """
                SELECT p.action, p.status, p.evidence_quote
                FROM proposals AS p
                JOIN contacts AS ct ON ct.id = p.contact_id
                WHERE ct.phone = %s
                """,
                (phone,),
            ).fetchall()
            outbound = conn.execute(
                """
                SELECT m.body, m.status
                FROM messages AS m
                JOIN conversations AS c ON c.id = m.conversation_id
                JOIN contacts AS ct ON ct.id = c.contact_id
                WHERE ct.phone = %s AND m.direction = 'out'
                """,
                (phone,),
            ).fetchone()
            mode = conn.execute(
                """
                SELECT c.mode
                FROM conversations AS c
                JOIN contacts AS ct ON ct.id = c.contact_id
                WHERE ct.phone = %s
                """,
                (phone,),
            ).fetchone()["mode"]
            assert outbound["status"] == "sent"
            assert outbound["body"] == expected
            if saved:
                assert deals == 1
                assert len(proposals) == 1
                assert proposals[0]["action"] == "move_stage"
                assert proposals[0]["status"] == "pending"
                assert proposals[0]["evidence_quote"] == body
                assert mode == "agent"
            else:
                assert deals == 0
                assert proposals == []
                assert mode == "human"
                assert "Anotei" not in outbound["body"]


def test_handoff_is_sent_in_the_customer_language(database_url):
    """Unknown stage: the sent reply and the conversation mode are read from the database."""
    import json

    from app.agent.graph import GraphAgent

    portuguese = "Vou chamar uma pessoa da equipe para cuidar disso."
    routes = {
        "+5511977002001": (
            "Necesito una propuesta para el techo",
            "es",
            "Voy a llamar a una persona del equipo para ocuparse de esto.",
        ),
        "+5511977002002": (
            "I need a quote for the roof",
            "en",
            "I will call someone from the team to take care of this.",
        ),
        "+5511977002003": (
            "preciso de uma proposta para o telhado",
            "pt",
            portuguese,
        ),
    }

    class _Model:
        def complete(self, messages):
            payload = json.loads(messages[-1]["content"])
            body = payload["customer_message"]
            language = next(item[1] for item in routes.values() if item[0] == body)
            turn = next(item for item in reversed(payload["history"]) if item["author"] == "customer")
            return json.dumps(
                {
                    "intent": "support",
                    "language": language,
                    "reply": None,
                    "changes": [
                        {
                            "action": "move_stage",
                            "stage_key": "archive",
                            "evidence_message_id": turn["message_id"],
                            "evidence_quote": body,
                        }
                    ],
                },
                ensure_ascii=False,
            )

    with connect(database_url) as conn:
        for phone, (body, _language, _expected) in routes.items():
            _seed(conn, body, phone=phone)
        conn.commit()
        worked = 0
        while _run(conn, GraphAgent(_Model())):
            worked += 1
            assert worked <= 6
        assert worked == 6
        for phone, (_body, _language, expected) in routes.items():
            proposals = conn.execute(
                """
                SELECT count(*) AS n
                FROM proposals AS p
                JOIN contacts AS ct ON ct.id = p.contact_id
                WHERE ct.phone = %s
                """,
                (phone,),
            ).fetchone()["n"]
            outbound = conn.execute(
                """
                SELECT m.body, m.status
                FROM messages AS m
                JOIN conversations AS c ON c.id = m.conversation_id
                JOIN contacts AS ct ON ct.id = c.contact_id
                WHERE ct.phone = %s AND m.direction = 'out'
                """,
                (phone,),
            ).fetchone()
            mode = conn.execute(
                """
                SELECT c.mode
                FROM conversations AS c
                JOIN contacts AS ct ON ct.id = c.contact_id
                WHERE ct.phone = %s
                """,
                (phone,),
            ).fetchone()["mode"]
            assert proposals == 0
            assert outbound["status"] == "sent"
            assert outbound["body"] == expected
            assert mode == "human"
            if expected != portuguese:
                assert portuguese not in outbound["body"]


PT_HANDOFF = "Vou chamar uma pessoa da equipe para cuidar disso."
ES_HANDOFF = "Voy a llamar a una persona del equipo para ocuparse de esto."
EN_HANDOFF = "I will call someone from the team to take care of this."
_HANDOFF_TEXT = {"pt": PT_HANDOFF, "es": ES_HANDOFF, "en": EN_HANDOFF}
_ACK_TEXT = {
    "pt": "Anotei o pedido e deixei a sugestão para uma pessoa confirmar.",
    "es": "Anoté el pedido y dejé la sugerencia para que una persona la confirme.",
    "en": "I noted the request and left the suggestion for a person to confirm.",
}
_REST_TEXT = {
    "pt": " O restante vai para uma pessoa da equipe.",
    "es": " El resto pasa a una persona del equipo.",
    "en": " The rest goes to a person on the team.",
}
_BOTH_TEXT = {
    "pt": "Anotei o pedido para uma pessoa confirmar e registrei o retorno.",
    "es": "Anoté el pedido para que una persona lo confirme y registré el seguimiento.",
    "en": "I noted the request for a person to confirm and recorded the follow-up.",
}


def _out_mode(conn, phone: str):
    outbound = conn.execute(
        """
        SELECT m.body, m.status
        FROM messages AS m
        JOIN conversations AS c ON c.id = m.conversation_id
        JOIN contacts AS ct ON ct.id = c.contact_id
        WHERE ct.phone = %s AND m.direction = 'out'
        """,
        (phone,),
    ).fetchone()
    mode = conn.execute(
        """
        SELECT c.mode
        FROM conversations AS c
        JOIN contacts AS ct ON ct.id = c.contact_id
        WHERE ct.phone = %s
        """,
        (phone,),
    ).fetchone()["mode"]
    count = conn.execute(
        """
        SELECT count(*) AS n
        FROM messages AS m
        JOIN conversations AS c ON c.id = m.conversation_id
        JOIN contacts AS ct ON ct.id = c.contact_id
        WHERE ct.phone = %s AND m.direction = 'out'
        """,
        (phone,),
    ).fetchone()["n"]
    return outbound, mode, count


def _sent_chunk_ids(conn, phone: str) -> list[int]:
    row = conn.execute(
        """
        SELECT m.sources
        FROM messages AS m
        JOIN conversations AS c ON c.id = m.conversation_id
        JOIN contacts AS ct ON ct.id = c.contact_id
        WHERE ct.phone = %s AND m.direction = 'out'
        """,
        (phone,),
    ).fetchone()
    return [item["chunk_id"] for item in row["sources"]]


def _drain(conn, agent, limit: int, *, rule=_rule, search=None):
    worked = 0
    while _run(conn, agent, rule=rule, search=search):
        worked += 1
        assert worked <= limit
    return worked


def test_person_request_outside_the_fixed_rule_uses_the_customer_language(database_url):
    """Graph label, no model: the sent sentence and the mode come from the database."""
    import json

    from app.agent.graph import GraphAgent
    from app.rules import fixed_rule

    # These miss the fixed rule, so the label settles them before the model.
    routes = {
        "+5511977100001": ("quero falar com vendedor", "pt"),
        "+5511977100002": ("Quiero hablar con una persona", "es"),
        "+5511977100003": ("I need to speak to a person", "en"),
        "+5511977100004": ("Talk to a person please", "en"),
        "+5511977100005": ("Necesito hablar con un humano", "es"),
        "+5511977100006": ("Quiero hablar con un asesor", "es"),
    }

    class _Model:
        def __init__(self):
            self.calls = 0

        def complete(self, messages):
            self.calls += 1
            return json.dumps({"intent": "other", "language": "pt", "reply": "unexpected reply"})

    model = _Model()
    with connect(database_url) as conn:
        for phone, (body, _language) in routes.items():
            _seed(conn, body, phone=phone)
        conn.commit()
        assert _drain(conn, GraphAgent(model), 12, rule=fixed_rule) == 12
        assert model.calls == 0
        for phone, (_body, language) in routes.items():
            outbound, mode, count = _out_mode(conn, phone)
            assert count == 1
            assert outbound["status"] == "sent"
            assert outbound["body"] == _HANDOFF_TEXT[language]
            assert mode == "human"


def test_model_and_policy_handoff_uses_the_customer_language(database_url):
    """Model intent, omitted language, handoff flag, forbidden reply, and an unbacked answer."""
    import json

    from app.agent.graph import DONT_KNOW, GraphAgent

    routes = {
        "+5511977200001": ("pode revisar o pedido do telhado", "human", "pt"),
        "+5511977200002": ("Puede revisar el pedido del techo", "human", "es"),
        "+5511977200003": ("Please review the roof order", "human", "en"),
        "+5511977200004": ("pode revisar a papelada do telhado", "unknown", "pt"),
        "+5511977200005": ("Necesito revisar el pedido del techo", "unknown", "es"),
        "+5511977200006": ("Please review the roof paperwork", "unknown", "en"),
        "+5511977200007": ("quero uma proposta para o telhado", "flag", "pt"),
        "+5511977200008": ("Necesito una propuesta para el techo", "flag", "es"),
        "+5511977200009": ("I need a quote for the shed", "flag", "en"),
        "+5511977200010": ("pode revisar o orcamento do telhado", "discount", "pt"),
        "+5511977200011": ("Necesito revisar el presupuesto", "discount", "es"),
        "+5511977200012": ("Please review the roof price", "discount", "en"),
        "+5511977200013": ("pode explicar o telhado", "unsure", "pt"),
        "+5511977200014": ("Necesito una explicacion del techo", "unsure", "es"),
        "+5511977200015": ("Please explain the roof", "unsure", "en"),
    }
    replies = {
        "pt": "Te dou 10% de desconto.",
        "es": "Hay un descuento de 10 hoy.",
        "en": "I will give you a discount.",
    }

    class _Model:
        def complete(self, messages):
            payload = json.loads(messages[-1]["content"])
            body = payload["customer_message"]
            kind, language = next(
                (item[1], item[2]) for item in routes.values() if item[0] == body
            )
            turn = next(item for item in reversed(payload["history"]) if item["author"] == "customer")
            if kind == "human":
                return json.dumps(
                    {"intent": "human_handoff", "language": language, "reply": None},
                    ensure_ascii=False,
                )
            if kind == "unknown":
                # Language omitted on purpose: the customer text has to decide.
                return json.dumps(
                    {
                        "intent": "support",
                        "reply": None,
                        "changes": [
                            {
                                "action": "move_stage",
                                "stage_key": "archive",
                                "evidence_message_id": turn["message_id"],
                                "evidence_quote": body,
                            }
                        ],
                    },
                    ensure_ascii=False,
                )
            if kind == "flag":
                return json.dumps(
                    {
                        "intent": "sales_interest",
                        "language": language,
                        "reply": None,
                        "handoff": True,
                        "changes": [
                            {
                                "action": "move_stage",
                                "stage_key": "proposal",
                                "evidence_message_id": turn["message_id"],
                                "evidence_quote": body,
                            }
                        ],
                    },
                    ensure_ascii=False,
                )
            if kind == "discount":
                return json.dumps(
                    {
                        "intent": "support",
                        "language": language,
                        "reply": replies[language],
                        "source_chunk_ids": [1],
                        "customer_request": "none",
                    },
                    ensure_ascii=False,
                )
            return json.dumps(
                {
                    "intent": "support",
                    "reply": "Claro.",
                    "source_chunk_ids": [99],
                    "customer_request": "none",
                },
                ensure_ascii=False,
            )

    class _Hit:
        def find(self, question, *, limit=5):
            from contracts.interfaces import Passage

            return [Passage(1, "Warranty", "Term", "A garantia é de 25 anos.", 0.9)]

    with connect(database_url) as conn:
        for phone, (body, _kind, _language) in routes.items():
            _seed(conn, body, phone=phone)
        conn.commit()
        assert _drain(conn, GraphAgent(_Model()), 30, search=_Hit()) == 30
        for phone, (_body, kind, language) in routes.items():
            outbound, mode, count = _out_mode(conn, phone)
            assert count == 1
            assert outbound["status"] == "sent"
            assert mode == "human"
            if kind == "unsure":
                assert outbound["body"] == DONT_KNOW[language]
            elif kind == "flag":
                assert outbound["body"] == _ACK_TEXT[language]
                deals, proposals = _counts(conn, phone)
                assert deals == 1
                assert proposals == 1
            else:
                assert outbound["body"] == _HANDOFF_TEXT[language]
            if language != "pt":
                assert PT_HANDOFF not in outbound["body"]


def test_unsaved_confirmation_hands_off_in_that_language(database_url):
    """Worker path: a confirmation with nothing stored becomes a handoff in the same language."""
    acks = {
        "pt": "Anotei o pedido e deixei a sugestão para uma pessoa confirmar.",
        "es": "Anoté el pedido y dejé la sugerencia para que una persona la confirme.",
        "en": "I noted the request and left the suggestion for a person to confirm.",
    }
    routes = {
        "+5511977300001": ("quero uma proposta no suporte", "pt"),
        "+5511977300002": ("quiero una propuesta de soporte", "es"),
        "+5511977300003": ("I need a proposal from support", "en"),
    }
    with connect(database_url) as conn:
        seeded = []
        for phone, (body, language) in routes.items():
            _seed(conn, body, phone=phone)
            seeded.append((phone, body, language))
        conn.commit()
        results = []
        for phone, body, language in seeded:
            inbound = conn.execute(
                """
                SELECT m.id
                FROM messages AS m
                JOIN conversations AS c ON c.id = m.conversation_id
                JOIN contacts AS ct ON ct.id = c.contact_id
                WHERE ct.phone = %s AND m.direction = 'in'
                """,
                (phone,),
            ).fetchone()
            results.append(
                AgentResult(
                    intent="support",
                    reply=acks[language],
                    changes=(ProposedChange("move_stage", "proposal", None, inbound["id"], body),),
                )
            )
        assert _drain(conn, Scripted(results), 6) == 6
        for phone, (_body, language) in routes.items():
            outbound, mode, count = _out_mode(conn, phone)
            deals = conn.execute(
                """
                SELECT count(*) AS n
                FROM deals AS d
                JOIN contacts AS ct ON ct.id = d.contact_id
                WHERE ct.phone = %s
                """,
                (phone,),
            ).fetchone()["n"]
            assert count == 1
            assert outbound["status"] == "sent"
            assert outbound["body"] == _HANDOFF_TEXT[language]
            assert mode == "human"
            assert deals == 0


def test_free_text_and_empty_reply_follow_the_save(database_url):
    """Support and other, with free text and with an empty reply, plus the quote control.

    The two free-text sentences are the ones from the package-1 report. A saved
    proposal still sends the confirmation and stays with the agent.
    """
    import json

    from app.agent.graph import GraphAgent
    from contracts.interfaces import Passage

    free = "Registrei sua proposta para a equipe avaliar."
    ack = "Anotei o pedido e deixei a sugestão para uma pessoa confirmar."
    house = "Quero um orçamento para a minha casa."
    support_free = "Qual é a garantia dos painéis? Pode registrar o pedido de proposta?"
    other_free = "Quero registrar uma proposta para painéis. Qual é a garantia dos painéis?"
    routes = {
        "+5511977600001": ("Pode registrar meu interesse no plano azul?", "support", "empty"),
        "+5511977600002": ("Quero registrar meu interesse no plano verde.", "other", "empty"),
        "+5511977600003": (support_free, "support", "free"),
        "+5511977600004": (other_free, "other", "free"),
        "+5511977600005": (house, "sales_interest", "saved"),
    }

    class _Model:
        def complete(self, messages):
            payload = json.loads(messages[-1]["content"])
            body = payload["customer_message"]
            intent, kind = next(
                (item[1], item[2]) for item in routes.values() if item[0] == body
            )
            turn = next(item for item in reversed(payload["history"]) if item["author"] == "customer")
            answer = {
                "intent": intent,
                "language": "pt",
                "reply": free if kind == "free" else None,
                "customer_request": "none",
                "changes": [
                    {
                        "action": "move_stage",
                        "stage_key": "proposal",
                        "evidence_message_id": turn["message_id"],
                        "evidence_quote": body,
                    }
                ],
            }
            if kind == "free":
                answer["source_chunk_ids"] = [6]
            return json.dumps(answer, ensure_ascii=False)

    class _Hit:
        def find(self, question, *, limit=5):
            return [Passage(6, "Warranty", "Term", "A garantia é de 25 anos.", 0.9)]

    with connect(database_url) as conn:
        for phone, (body, _intent, _kind) in routes.items():
            _seed(conn, body, phone=phone)
        conn.commit()
        assert _drain(conn, GraphAgent(_Model()), 10, search=_Hit()) == 10
        for phone, (body, _intent, kind) in routes.items():
            outbound, mode, count = _out_mode(conn, phone)
            deals = conn.execute(
                """
                SELECT s.key
                FROM deals AS d
                JOIN stages AS s ON s.id = d.stage_id
                JOIN contacts AS ct ON ct.id = d.contact_id
                WHERE ct.phone = %s
                """,
                (phone,),
            ).fetchall()
            proposals = conn.execute(
                """
                SELECT p.action, p.status, p.evidence_quote
                FROM proposals AS p
                JOIN contacts AS ct ON ct.id = p.contact_id
                WHERE ct.phone = %s
                """,
                (phone,),
            ).fetchall()
            assert count == 1
            assert outbound["status"] == "sent"
            if kind == "saved":
                assert len(deals) == 1
                assert deals[0]["key"] == "new"
                assert len(proposals) == 1
                assert proposals[0]["action"] == "move_stage"
                assert proposals[0]["status"] == "pending"
                assert proposals[0]["evidence_quote"] == body
                assert outbound["body"] == ack
                assert mode == "agent"
            else:
                assert deals == []
                assert proposals == []
                assert outbound["body"] == PT_HANDOFF
                assert free not in outbound["body"]
                assert mode == "human"


def test_fixed_rule_person_request_sends_one_notice(database_url):
    """The fixed attendant phrase sends one notice. A doubt or media is not in this list."""
    import json

    from app.agent.graph import GraphAgent
    from app.rules import fixed_rule

    routes = {
        "+5511977400001": (
            "quero falar com um atendente",
            "Uma pessoa da equipe vai atender.",
        ),
        "+5511977400002": (
            "I need a human",
            "Someone from the team will take care of this.",
        ),
        "+5511977400003": (
            "Quiero hablar con un agent",
            "Una persona del equipo va a atender.",
        ),
    }

    class _Model:
        def __init__(self):
            self.calls = 0

        def complete(self, messages):
            self.calls += 1
            return json.dumps({"intent": "other", "language": "pt", "reply": PT_HANDOFF})

    model = _Model()
    with connect(database_url) as conn:
        for phone, (body, _expected) in routes.items():
            _seed(conn, body, phone=phone)
        conn.commit()
        assert _drain(conn, GraphAgent(model), 6, rule=fixed_rule) == 6
        assert model.calls == 0
        for phone, (_body, expected) in routes.items():
            outbound, mode, count = _out_mode(conn, phone)
            assert count == 1
            assert outbound["status"] == "sent"
            assert outbound["body"] == expected
            assert mode == "human"


def test_model_failure_calls_a_person_and_sends_nothing(database_url):
    """Quota and timeout: three attempts, then human mode with no sentence, in three languages."""
    scripted = {
        "+5511977500001": "quero revisar o telhado",
        "+5511977500002": "Necesito revisar el techo",
        "+5511977500003": "Please review the roof",
    }

    with connect(database_url) as conn:
        for phone, body in scripted.items():
            _seed(conn, body, phone=phone)
        conn.commit()
        failures = [AgentUnavailable("quota")] * 5 + [AgentUnavailable("timeout")] * 4
        agent = Scripted(failures)
        assert _drain(conn, agent, 9) == 9
        assert agent.calls == 9
        for phone in scripted:
            outbound, mode, count = _out_mode(conn, phone)
            assert count == 0
            assert outbound is None
            assert mode == "human"


def test_invalid_model_output_sends_one_attendant_notice(database_url):
    """An answer outside the schema: a person at once and one fixed notice, never the model text."""
    from app.agent.graph import GraphAgent

    cases = {
        "+5511977500004": ("pode olhar o telhado de novo", "Uma pessoa da equipe vai atender."),
        "+5511977500005": (
            "Necesito mirar el techo otra vez",
            "Una persona del equipo va a atender.",
        ),
        "+5511977500006": (
            "Please look at the roof again",
            "Someone from the team will take care of this.",
        ),
    }

    class _Broken:
        def __init__(self):
            self.calls = 0

        def complete(self, messages):
            self.calls += 1
            return '{"intent": "greeting", "language": "en", "reply": "INVALID-TEXT"}'

    model = _Broken()
    agent = GraphAgent(model)
    sender = LocalSender()
    seeded = []
    with connect(database_url) as conn:
        for phone, (body, _notice) in cases.items():
            seeded.append(_seed(conn, body, phone=phone))
        conn.commit()
        worked = 0
        while _run(conn, agent, sender):
            worked += 1
            assert worked <= 2 * len(cases)
        assert model.calls == len(cases)
        assert sorted(item["body"] for item in sender.sent) == sorted(
            notice for _body, notice in cases.values()
        )
        for phone, (_body, notice) in cases.items():
            outbound, mode, count = _out_mode(conn, phone)
            assert count == 1
            assert outbound["status"] == "sent"
            assert outbound["body"] == notice
            assert mode == "human"

        # A later message in the same chat gets no second notice.
        for (_contact, conversation_id, _message, _job), (body, _notice) in zip(
            seeded, cases.values(), strict=True
        ):
            message = conn.execute(
                """
                INSERT INTO messages (conversation_id, direction, author, body, status)
                VALUES (%s, 'in', 'customer', %s, 'received')
                RETURNING id
                """,
                (conversation_id, body),
            ).fetchone()
            conn.execute(
                "INSERT INTO jobs (kind, message_id) VALUES ('process_inbound', %s)",
                (message["id"],),
            )
        conn.commit()
        while _run(conn, agent, sender):
            worked += 1
            assert worked <= 3 * len(cases)
        assert model.calls == len(cases)
        assert len(sender.sent) == len(cases)
        for phone in cases:
            assert _out_mode(conn, phone)[2] == 1


def test_sales_interest_creates_one_deal_reply_and_source(database_url):
    agent = Scripted([
        AgentResult(
            intent="sales_interest",
            reply="A garantia cobre 25 anos.",
            source_chunk_ids=(1, 99),
            changes=(ProposedChange("move_stage", "proposal", None, 1, "garantia cobre"),),
            follow_up_title="Call",
            follow_up_in_hours=4,
        )
    ])
    sender = LocalSender()
    with connect(database_url) as conn:
        chunk_body = "A garantia cobre 25 anos de painéis solares."
        chunk_id = _chunk(conn, chunk_body)
        conn.commit()
        _seed(conn, "quero a garantia cobre no telhado")
        conn.commit()
        # The evidence id is the inbound message. Rebuild the scripted change after the id exists.
        inbound = conn.execute("SELECT id, body FROM messages WHERE direction = 'in'").fetchone()
        agent.results[0] = AgentResult(
            intent="sales_interest",
            reply="A garantia cobre 25 anos.",
            source_chunk_ids=(chunk_id, 99),
            changes=(
                ProposedChange("move_stage", "proposal", None, inbound["id"], "garantia cobre"),
            ),
            follow_up_title="Call",
            follow_up_in_hours=4,
        )
        assert _run(conn, agent, sender) is True
        assert _run(conn, agent, sender) is True
        deals = conn.execute(
            """
            SELECT s.key FROM deals d JOIN stages s ON s.id = d.stage_id
            """
        ).fetchall()
        assert [row["key"] for row in deals] == ["new"]
        events = conn.execute("SELECT actor, action FROM deal_events").fetchall()
        assert events[0]["actor"] == "agent" and events[0]["action"] == "created"
        outbound = conn.execute(
            "SELECT body, status, sources FROM messages WHERE direction = 'out'"
        ).fetchone()
        assert outbound["status"] == "sent"
        # The save asked for a proposal and a follow-up, so the code sentence replaces the model.
        assert outbound["body"] == _BOTH_TEXT["pt"]
        assert "garantia" not in outbound["body"].lower()
        assert outbound["sources"] == []
        proposal = conn.execute("SELECT action, status, before, after FROM proposals").fetchone()
        assert proposal["status"] == "pending"
        assert proposal["action"] == "move_stage"
        assert set(proposal["before"]) == {"stage_id"}
        assert set(proposal["after"]) == {"stage_id"}
        assert conn.execute("SELECT count(*) AS n FROM tasks").fetchone()["n"] == 1
        assert len(sender.sent) == 1
        assert _run(conn, agent, sender) is False


def test_second_open_deal_is_not_created_and_old_proposal_expires(database_url):
    with connect(database_url) as conn:
        contact, conversation, first_id, _job = _seed(conn, "quero comprar paineis")
        del _job
        stage_new = conn.execute("SELECT id FROM stages WHERE key = 'new'").fetchone()["id"]
        stage_proposal = conn.execute("SELECT id FROM stages WHERE key = 'proposal'").fetchone()["id"]
        conn.execute(
            """
            INSERT INTO deals (contact_id, title, stage_id, position, created_at)
            VALUES (%s, 'Older deal', %s, 1, clock_timestamp() - interval '2 days')
            """,
            (contact, stage_new),
        )
        newer = conn.execute(
            """
            INSERT INTO deals (contact_id, title, stage_id, position, created_at)
            VALUES (%s, 'New', %s, 2, clock_timestamp() - interval '1 day')
            RETURNING id
            """,
            (contact, stage_new),
        ).fetchone()
        conn.execute(
            """
            INSERT INTO proposals (
                contact_id, deal_id, deal_version, conversation_id,
                evidence_message_id, evidence_quote, action, before, after
            )
            VALUES (%s, %s, 1, %s, %s, 'quero comprar', 'move_stage',
                    '{"stage_id": 1}'::jsonb, '{"stage_id": 2}'::jsonb)
            """,
            (contact, newer["id"], conversation, first_id),
        )
        conn.commit()
        agent = Scripted([
            AgentResult(
                intent="sales_interest",
                reply="Vamos para a proposta.",
                changes=(
                    ProposedChange("move_stage", "proposal", None, first_id, "quero comprar"),
                ),
            )
        ])
        assert _run(conn, agent) is True
        assert conn.execute("SELECT count(*) AS n FROM deals").fetchone()["n"] == 2
        pending = conn.execute(
            """
            SELECT deal_id, status, after FROM proposals WHERE status = 'pending'
            """
        ).fetchall()
        expired = conn.execute(
            "SELECT status FROM proposals WHERE status = 'expired'"
        ).fetchall()
        assert len(pending) == 1
        assert pending[0]["deal_id"] == newer["id"]
        assert pending[0]["after"]["stage_id"] == stage_proposal
        assert len(expired) == 1


def test_opt_out_confirms_once_and_stuck_send_is_not_retried(database_url):
    with connect(database_url) as conn:
        _seed(conn, "parar")
        conn.commit()
        agent = Scripted([AgentResult(intent="sales_interest", reply="oferta")])
        sender = LocalSender()
        assert _run(conn, agent, sender) is True
        contact = conn.execute("SELECT opted_out_at FROM contacts").fetchone()
        mode = conn.execute("SELECT mode FROM conversations").fetchone()
        queued = conn.execute(
            "SELECT body, status FROM messages WHERE direction = 'out'"
        ).fetchone()
        assert contact["opted_out_at"] is not None
        assert mode["mode"] == "agent"
        assert sender.sent == []
        assert queued["status"] == "queued"
        assert queued["body"] == "Certo. Você não vai receber mais mensagens."
        assert _run(conn, agent, sender) is True
        assert sender.sent[0]["body"] == queued["body"]

        conn.execute(
            """
            INSERT INTO messages (conversation_id, direction, author, body, status)
            SELECT id, 'in', 'customer', 'quanto custa o plano?', 'received'
            FROM conversations
            """
        )
        conn.execute(
            """
            INSERT INTO jobs (kind, message_id)
            SELECT 'process_inbound', id FROM messages WHERE body = 'quanto custa o plano?'
            """
        )
        conn.commit()
        assert _run(conn, agent, sender) is True
        assert agent.calls == 0
        still_out = conn.execute("SELECT opted_out_at FROM contacts").fetchone()
        later = conn.execute("SELECT mode FROM conversations").fetchone()
        assert still_out["opted_out_at"] is not None
        assert later["mode"] == "human"
        assert len(sender.sent) == 1
        assert conn.execute(
            "SELECT count(*) AS n FROM messages WHERE direction = 'out'"
        ).fetchone()["n"] == 1

        outbound = conn.execute(
            """
            INSERT INTO messages (conversation_id, direction, author, body, status)
            SELECT id, 'out', 'agent', 'nao devo sair', 'queued' FROM conversations
            RETURNING id
            """
        ).fetchone()
        conn.execute(
            """
            INSERT INTO jobs (kind, message_id, status, locked_at, attempts)
            VALUES ('send_message', %s, 'running', clock_timestamp() - interval '5 minutes', 1)
            """,
            (outbound["id"],),
        )
        conn.commit()
        assert _run(conn, agent, sender) is False
        job = conn.execute(
            "SELECT status, last_error FROM jobs WHERE message_id = %s",
            (outbound["id"],),
        ).fetchone()
        message = conn.execute(
            "SELECT status FROM messages WHERE id = %s",
            (outbound["id"],),
        ).fetchone()
        assert job["status"] == "dead"
        assert message["status"] == "failed"
        assert len(sender.sent) == 1


def test_unavailable_agent_is_retried_then_handed_over(database_url):
    with connect(database_url) as conn:
        _seed(conn, "quero um orcamento")
        conn.commit()
        agent = Scripted([AgentUnavailable("quota"), AgentUnavailable("quota"), AgentUnavailable("quota")])
        sender = LocalSender()
        assert _run(conn, agent, sender) is True
        assert _run(conn, agent, sender) is True
        assert _run(conn, agent, sender) is True
        job = conn.execute("SELECT status FROM jobs WHERE kind = 'process_inbound'").fetchone()
        mode = conn.execute("SELECT mode FROM conversations").fetchone()
        assert job["status"] == "done"
        assert mode["mode"] == "human"
        assert agent.calls == 3
        assert sender.sent == []


def test_closed_window_fails_the_send_without_calling_transport(database_url):
    with connect(database_url) as conn:
        _contact, conversation, _message, _job = _seed(
            conn, "ainda aí?", inbound_age=timedelta(hours=25)
        )
        conn.execute("UPDATE jobs SET status = 'done' WHERE kind = 'process_inbound'")
        outbound = conn.execute(
            """
            INSERT INTO messages (conversation_id, direction, author, body, status)
            VALUES (%s, 'out', 'agent', 'resposta atrasada', 'queued')
            RETURNING id
            """,
            (conversation,),
        ).fetchone()
        conn.execute(
            "INSERT INTO jobs (kind, message_id) VALUES ('send_message', %s)",
            (outbound["id"],),
        )
        conn.commit()
        sender = LocalSender()
        agent = Scripted([])
        assert _run(conn, agent, sender) is True
        status = conn.execute(
            "SELECT status FROM messages WHERE id = %s",
            (outbound["id"],),
        ).fetchone()
        job = conn.execute(
            "SELECT status, last_error FROM jobs WHERE kind = 'send_message'"
        ).fetchone()
        assert status["status"] == "failed"
        assert job["status"] == "done"
        assert job["last_error"] == "window_closed"
        assert sender.sent == []


def test_stuck_inbound_returns_to_the_queue_and_commits_once(database_url):
    with connect(database_url) as conn:
        _seed(conn, "quero comprar")
        conn.execute(
            """
            UPDATE jobs
            SET status = 'running',
                attempts = 1,
                locked_at = clock_timestamp() - interval '5 minutes'
            WHERE kind = 'process_inbound'
            """
        )
        conn.commit()
        agent = Scripted([AgentResult(intent="sales_interest", reply="Olá.")])
        sender = LocalSender()
        assert _run(conn, agent, sender) is True
        assert _run(conn, agent, sender) is True
        assert conn.execute("SELECT count(*) AS n FROM deals").fetchone()["n"] == 1
        assert conn.execute(
            "SELECT count(*) AS n FROM messages WHERE direction = 'out'"
        ).fetchone()["n"] == 1
        assert len(sender.sent) == 1
        assert _run(conn, agent, sender) is False


def _counts(conn, phone: str) -> tuple[int, int]:
    deals = conn.execute(
        """
        SELECT count(*) AS n
        FROM deals AS d
        JOIN contacts AS ct ON ct.id = d.contact_id
        WHERE ct.phone = %s
        """,
        (phone,),
    ).fetchone()["n"]
    proposals = conn.execute(
        """
        SELECT count(*) AS n
        FROM proposals AS p
        JOIN contacts AS ct ON ct.id = p.contact_id
        WHERE ct.phone = %s
        """,
        (phone,),
    ).fetchone()["n"]
    return deals, proposals


def test_informed_language_is_kept_when_nothing_is_saved(database_url):
    """No card, valid proposal stage, language the model already resolved. Policy path."""
    import json

    from app.agent.graph import GraphAgent
    from contracts.interfaces import Passage

    routes = {
        "+5511977900001": (
            "support",
            "en",
            "Panels stopped working. Replacement estimate requested.",
        ),
        "+5511977900002": ("other", "es", "Solicito cotización urgente."),
    }

    class _Search:
        def find(self, question: str, *, limit: int = 5):
            return [Passage(6, "Warranty", "Term", "A garantia dos painéis é de 25 anos.", 0.9)]

    class _Model:
        def complete(self, messages):
            payload = json.loads(messages[-1]["content"])
            body = payload["customer_message"]
            intent, language, _text = next(item for item in routes.values() if item[2] == body)
            turn = next(item for item in reversed(payload["history"]) if item["author"] == "customer")
            return json.dumps(
                {
                    "intent": intent,
                    "language": language,
                    "reply": body,
                    "source_chunk_ids": [6],
                    "changes": [
                        {
                            "action": "move_stage",
                            "stage_key": "proposal",
                            "evidence_message_id": turn["message_id"],
                            "evidence_quote": body,
                        }
                    ],
                },
                ensure_ascii=False,
            )

    with connect(database_url) as conn:
        for phone, (_intent, _language, body) in routes.items():
            _seed(conn, body, phone=phone)
        conn.commit()
        assert _drain(conn, GraphAgent(_Model()), 4, search=_Search()) == 4
        for phone, (_intent, language, _body) in routes.items():
            outbound, mode, count = _out_mode(conn, phone)
            deals, proposals = _counts(conn, phone)
            assert count == 1
            assert outbound["status"] == "sent"
            assert outbound["body"] == _HANDOFF_TEXT[language]
            assert PT_HANDOFF not in outbound["body"]
            assert mode == "human"
            assert deals == 0
            assert proposals == 0


def test_the_store_keeps_the_language_when_the_write_saves_nothing(database_url):
    """Same phrases, valid stage, no card. The store rewrites a plan that saved zero rows."""
    from dataclasses import replace

    from app.worker.policy import ProposalSpec, plan_from_agent
    from app.worker.store import apply_plan, claim, load_inbound

    routes = (
        (
            "+5511977900011",
            "support",
            "en",
            "Panels stopped working. Replacement estimate requested.",
        ),
        ("+5511977900012", "other", "es", "Solicito cotización urgente."),
    )
    with connect(database_url) as conn:
        for phone, _intent, _language, body in routes:
            _seed(conn, body, phone=phone)
        conn.commit()
        for _phone, intent, language, body in routes:
            with conn.transaction():
                job = claim(conn)
                assert job is not None and job["kind"] == "process_inbound"
                state = load_inbound(conn, job["message_id"])
                assert state["body"] == body
                fields = {
                    "intent": intent,
                    "reply": body,
                    "changes": (
                        ProposedChange("move_stage", "proposal", None, state["message_id"], body),
                    ),
                }
                if "language" in AgentResult.__dataclass_fields__:
                    fields["language"] = language
                result = AgentResult(**fields)
                plan = plan_from_agent(
                    result,
                    open_deal=None,
                    messages=state["messages"],
                    stages=state["stages"],
                    conversation_id=state["conversation_id"],
                )
                plan = replace(
                    plan,
                    proposals=(
                        ProposalSpec(
                            action="move_stage",
                            before={"stage_id": 1},
                            after={"stage_id": 3},
                            evidence_message_id=state["message_id"],
                            evidence_quote=body,
                        ),
                    ),
                )
                extra = {}
                if "language" in apply_plan.__code__.co_varnames:
                    extra["language"] = getattr(result, "language", None)
                apply_plan(conn, job, state, plan, [], **extra)
        assert _drain(conn, Scripted([]), 2) == 2
        for phone, _intent, language, _body in routes:
            outbound, mode, count = _out_mode(conn, phone)
            deals, proposals = _counts(conn, phone)
            assert count == 1
            assert outbound["status"] == "sent"
            assert outbound["body"] == _HANDOFF_TEXT[language]
            assert mode == "human"
            assert deals == 0
            assert proposals == 0


def test_a_discarded_change_is_not_confirmed(database_url):
    """Free confirmation, evidence that does not match, no saved proposal."""
    import json

    from app.agent.graph import GraphAgent
    from contracts.interfaces import Passage

    free = "Registrei sua proposta para a equipe avaliar."
    routes = {
        "+5511977900021": ("support", "Qual é a garantia dos painéis?"),
        "+5511977900022": ("sales_interest", "Quero um orçamento para a minha casa."),
    }

    class _Search:
        def find(self, question: str, *, limit: int = 5):
            return [Passage(6, "Warranty", "Term", "A garantia dos painéis é de 25 anos.", 0.9)]

    class _Model:
        def complete(self, messages):
            payload = json.loads(messages[-1]["content"])
            body = payload["customer_message"]
            intent = next(item[0] for item in routes.values() if item[1] == body)
            turn = next(item for item in reversed(payload["history"]) if item["author"] == "customer")
            return json.dumps(
                {
                    "intent": intent,
                    "language": "pt",
                    "reply": free,
                    "source_chunk_ids": [6],
                    "changes": [
                        {
                            "action": "move_stage",
                            "stage_key": "proposal",
                            "evidence_message_id": turn["message_id"],
                            "evidence_quote": "this sentence is missing from the message",
                        }
                    ],
                },
                ensure_ascii=False,
            )

    with connect(database_url) as conn:
        for phone, (_intent, body) in routes.items():
            _seed(conn, body, phone=phone)
        conn.commit()
        assert _drain(conn, GraphAgent(_Model()), 4, search=_Search()) == 4
        for phone, (intent, _body) in routes.items():
            outbound, mode, count = _out_mode(conn, phone)
            deals, proposals = _counts(conn, phone)
            assert count == 1
            assert outbound["status"] == "sent"
            assert outbound["body"] == PT_HANDOFF
            assert free not in outbound["body"]
            assert mode == "human"
            assert proposals == 0
            assert deals == (1 if intent == "sales_interest" else 0)


def test_seventh_review_discards_are_not_confirmed(database_url):
    """Check response text, language, absence of proposals and human handoff.

    A saved proposal is covered by test_free_text_and_empty_reply_follow_the_save.
    A plain answer, with no confirmation and no change, still goes out.
    """
    import json

    from app.agent.graph import DONT_KNOW, GraphAgent
    from contracts.interfaces import Passage

    free = "Registrei sua proposta para a equipe avaliar."
    plain = "A garantia dos painéis é de 25 anos."
    # phone, intent, body, kind, card already open
    cases = (
        ("+5511977900101", "support", "Qual é a garantia dos painéis?", "evidence", False),
        ("+5511977900102", "other", "Quero saber a garantia dos painéis.", "evidence", False),
        ("+5511977900103", "sales_interest", "Quero um orçamento para a minha casa.", "evidence", False),
        ("+5511977900104", "support", "Os painéis pararam de funcionar ontem.", "unknown", False),
        ("+5511977900105", "sales_interest", "Quero painéis para o telhado da casa.", "unknown", False),
        ("+5511977900106", "support", "A conta de luz veio alta neste mês.", "value", False),
        ("+5511977900107", "sales_interest", "Quero instalar painéis na minha casa.", "value", False),
        ("+5511977900108", "support", "Pode me passar o contato do vendedor?", "owner", False),
        ("+5511977900109", "support", "A garantia cobre os painéis do telhado.", "evidence", True),
        ("+5511977900110", "support", "O inversor do telhado parou hoje.", "unknown", True),
        ("+5511977900111", "support", "Os painéis do telhado seguem iguais.", "noop", True),
        ("+5511977900112", "support", "Qual é o prazo da garantia dos painéis?", "none", False),
        ("+5511977900113", "sales_interest", "Quanto custa o kit para a minha casa?", "none", False),
        ("+5511977900114", "support", "A garantia dos painéis instalados é longa.", "plain", False),
    )
    by_body = {body: (intent, kind) for _phone, intent, body, kind, _card in cases}
    cited: dict[str, int] = {}  # id of the stored chunk, filled before the worker runs

    class _Search:
        def find(self, question: str, *, limit: int = 5):
            return [Passage(cited["chunk"], "Warranty", "Term", plain, 0.9)]

    class _Model:
        def complete(self, messages):
            payload = json.loads(messages[-1]["content"])
            body = payload["customer_message"]
            intent, kind = by_body[body]
            turn = next(item for item in reversed(payload["history"]) if item["author"] == "customer")
            message_id = turn["message_id"]
            change = None
            if kind == "evidence":
                change = {
                    "action": "move_stage",
                    "stage_key": "proposal",
                    "evidence_message_id": message_id,
                    "evidence_quote": "this sentence is missing from the message",
                }
            elif kind == "unknown":
                change = {
                    "action": "move_stage",
                    "stage_key": "archive",
                    "evidence_message_id": message_id,
                    "evidence_quote": body,
                }
            elif kind == "value":
                change = {
                    "action": "set_value",
                    "value_cents": 900000,
                    "evidence_message_id": message_id,
                    "evidence_quote": body,
                }
            elif kind == "owner":
                change = {
                    "action": "set_owner",
                    "evidence_message_id": message_id,
                    "evidence_quote": body,
                }
            elif kind == "noop":
                change = {
                    "action": "move_stage",
                    "stage_key": "new",
                    "evidence_message_id": message_id,
                    "evidence_quote": body,
                }
            answer = {
                "intent": intent,
                "language": "pt",
                "reply": plain if kind == "plain" else free,
                "source_chunk_ids": [cited["chunk"]],
                "customer_request": "none",
                "changes": [] if change is None else [change],
            }
            return json.dumps(answer, ensure_ascii=False)

    with connect(database_url) as conn:
        cited["chunk"] = _chunk(conn, plain)
        stage_new = conn.execute("SELECT id FROM stages WHERE key = 'new'").fetchone()["id"]
        for phone, _intent, body, _kind, card in cases:
            contact, _conversation, _message, _job = _seed(conn, body, phone=phone)
            if card:
                conn.execute(
                    """
                    INSERT INTO deals (contact_id, title, stage_id, position)
                    VALUES (%s, 'Open deal', %s, 1)
                    """,
                    (contact, stage_new),
                )
        conn.commit()
        assert _drain(conn, GraphAgent(_Model()), len(cases) * 2, search=_Search()) == len(cases) * 2
        for phone, intent, _body, kind, card in cases:
            outbound, mode, count = _out_mode(conn, phone)
            deals, proposals = _counts(conn, phone)
            assert count == 1
            assert outbound["status"] == "sent"
            assert proposals == 0
            if kind == "plain":
                assert outbound["body"] == plain
                assert _sent_chunk_ids(conn, phone) == [cited["chunk"]]
                assert mode == "agent"
                assert deals == 0
            else:
                # "none" has nothing to save, so the barrier may answer before the worker does:
                # the fixed "do not know" or the excerpt. Both still call a person.
                allowed = (PT_HANDOFF, DONT_KNOW["pt"], plain) if kind == "none" else (PT_HANDOFF,)
                assert outbound["body"] in allowed
                assert free not in outbound["body"]
                assert mode == "human"
                assert deals == (1 if card or intent == "sales_interest" else 0)


def _latest_out(conn, phone: str):
    return conn.execute(
        """
        SELECT m.body, m.status
        FROM messages AS m
        JOIN conversations AS c ON c.id = m.conversation_id
        JOIN contacts AS ct ON ct.id = c.contact_id
        WHERE ct.phone = %s AND m.direction = 'out'
        ORDER BY m.id DESC
        LIMIT 1
        """,
        (phone,),
    ).fetchone()


def _stage_key(conn, phone: str):
    row = conn.execute(
        """
        SELECT s.key
        FROM deals AS d
        JOIN stages AS s ON s.id = d.stage_id
        JOIN contacts AS ct ON ct.id = d.contact_id
        WHERE ct.phone = %s
        """,
        (phone,),
    ).fetchone()
    return None if row is None else row["key"]


def _task_count(conn, phone: str) -> int:
    return conn.execute(
        """
        SELECT count(*) AS n
        FROM tasks AS t
        JOIN deals AS d ON d.id = t.deal_id
        JOIN contacts AS ct ON ct.id = d.contact_id
        WHERE ct.phone = %s
        """,
        (phone,),
    ).fetchone()["n"]


def test_the_sent_sentence_matches_only_what_was_stored(database_url):
    """Any model text, including one made up here, confirms only the rows in the database."""
    partial_phone = "+5511977810001"
    partial_body = "Quiero una propuesta para la casa."
    follow_phone = "+5511977810002"
    follow_body = "preciso de ajuda com o telhado"
    both_phone = "+5511977810003"
    both_body = "Quero um orçamento para a minha casa."
    repeat_phone = "+5511977810004"
    repeat_body = "Quero um orçamento para o telhado."
    again_body = "Pode mandar a proposta de novo."
    done_phone = "+5511977810005"
    done_body = "A proposta deste telhado ja esta pedida."
    invented = {
        partial_phone: "INVENTADO-PARCIAL",
        follow_phone: "INVENTADO-RETORNO",
        both_phone: "INVENTADO-AMBOS",
        repeat_phone: "INVENTADO-REPETE",
        done_phone: "INVENTADO-JA-FEITO",
    }
    with connect(database_url) as conn:
        _seed(conn, partial_body, phone=partial_phone)
        _seed(conn, follow_body, phone=follow_phone)
        _seed(conn, both_body, phone=both_phone)
        _seed(conn, repeat_body, phone=repeat_phone)
        done_contact, _conversation, done_message, _job = _seed(conn, done_body, phone=done_phone)
        proposal_stage = conn.execute("SELECT id FROM stages WHERE key = 'proposal'").fetchone()["id"]
        conn.execute(
            """
            INSERT INTO deals (contact_id, title, stage_id, position)
            VALUES (%s, 'Already at proposal', %s, 1)
            """,
            (done_contact, proposal_stage),
        )
        ids = {}
        for phone in (partial_phone, follow_phone, both_phone, repeat_phone):
            ids[phone] = conn.execute(
                """
                SELECT m.id
                FROM messages AS m
                JOIN conversations AS c ON c.id = m.conversation_id
                JOIN contacts AS ct ON ct.id = c.contact_id
                WHERE ct.phone = %s AND m.direction = 'in'
                """,
                (phone,),
            ).fetchone()["id"]
        conn.commit()
        partial_id = ids[partial_phone]
        repeat_id = ids[repeat_phone]
        both_id = ids[both_phone]
        agent = Scripted(
            [
                AgentResult(
                    intent="sales_interest",
                    reply=invented[partial_phone],
                    language="es",
                    changes=(
                        ProposedChange("move_stage", "proposal", None, partial_id, partial_body),
                        ProposedChange("set_value", None, 60000, partial_id, "frase que não está"),
                    ),
                ),
                AgentResult(
                    intent="support",
                    reply=invented[follow_phone],
                    language="pt",
                    follow_up_title="Call",
                    follow_up_in_hours=4,
                ),
                AgentResult(
                    intent="sales_interest",
                    reply=invented[both_phone],
                    language="pt",
                    changes=(ProposedChange("move_stage", "proposal", None, both_id, both_body),),
                    follow_up_title="Call",
                    follow_up_in_hours=4,
                ),
                AgentResult(
                    intent="sales_interest",
                    reply=invented[repeat_phone],
                    language="pt",
                    changes=(
                        ProposedChange("move_stage", "proposal", None, repeat_id, repeat_body),
                    ),
                ),
                AgentResult(
                    intent="other",
                    reply=invented[done_phone],
                    language="pt",
                    changes=(
                        ProposedChange("move_stage", "proposal", None, done_message, done_body),
                    ),
                ),
            ]
        )
        assert _drain(conn, agent, 10) == 10

        outbound, mode, count = _out_mode(conn, partial_phone)
        _deals, proposals = _counts(conn, partial_phone)
        assert count == 1
        assert outbound["body"] == _ACK_TEXT["es"] + _REST_TEXT["es"]
        assert invented[partial_phone] not in outbound["body"]
        assert mode == "human"
        assert proposals == 1
        assert _stage_key(conn, partial_phone) == "new"
        assert _task_count(conn, partial_phone) == 0

        outbound, mode, count = _out_mode(conn, follow_phone)
        deals, proposals = _counts(conn, follow_phone)
        assert count == 1
        assert outbound["body"] == PT_HANDOFF
        assert invented[follow_phone] not in outbound["body"]
        assert mode == "human"
        assert deals == 0
        assert proposals == 0
        assert _task_count(conn, follow_phone) == 0

        outbound, mode, count = _out_mode(conn, both_phone)
        _deals, proposals = _counts(conn, both_phone)
        assert count == 1
        assert outbound["body"] == _BOTH_TEXT["pt"]
        assert invented[both_phone] not in outbound["body"]
        assert mode == "agent"
        assert proposals == 1
        assert _stage_key(conn, both_phone) == "new"
        assert _task_count(conn, both_phone) == 1

        outbound, mode, count = _out_mode(conn, repeat_phone)
        assert count == 1
        assert outbound["body"] == _ACK_TEXT["pt"]
        assert invented[repeat_phone] not in outbound["body"]
        assert mode == "agent"
        assert _stage_key(conn, repeat_phone) == "new"
        pending = conn.execute(
            """
            SELECT count(*) AS n
            FROM proposals AS p
            JOIN contacts AS ct ON ct.id = p.contact_id
            WHERE ct.phone = %s AND p.status = 'pending'
            """,
            (repeat_phone,),
        ).fetchone()["n"]
        assert pending == 1

        outbound, mode, count = _out_mode(conn, done_phone)
        _deals, proposals = _counts(conn, done_phone)
        assert count == 1
        assert outbound["body"] == PT_HANDOFF
        assert invented[done_phone] not in outbound["body"]
        assert mode == "human"
        assert proposals == 0
        assert _stage_key(conn, done_phone) == "proposal"

        conversation = conn.execute(
            """
            SELECT c.id
            FROM conversations AS c
            JOIN contacts AS ct ON ct.id = c.contact_id
            WHERE ct.phone = %s
            """,
            (repeat_phone,),
        ).fetchone()["id"]
        conn.execute(
            "UPDATE conversations SET last_inbound_at = clock_timestamp() WHERE id = %s",
            (conversation,),
        )
        again = conn.execute(
            """
            INSERT INTO messages (conversation_id, direction, author, body, status)
            VALUES (%s, 'in', 'customer', %s, 'received')
            RETURNING id
            """,
            (conversation, again_body),
        ).fetchone()
        conn.execute(
            "INSERT INTO jobs (kind, message_id) VALUES ('process_inbound', %s)",
            (again["id"],),
        )
        conn.commit()
        agent.results.append(
            AgentResult(
                intent="other",
                reply="INVENTADO-REPETE-2",
                language="pt",
                changes=(ProposedChange("move_stage", "proposal", None, again["id"], again_body),),
            )
        )
        assert _drain(conn, agent, 2) == 2
        latest = _latest_out(conn, repeat_phone)
        assert latest["body"] == _ACK_TEXT["pt"]
        assert "INVENTADO-REPETE-2" not in latest["body"]
        assert _stage_key(conn, repeat_phone) == "new"
        statuses = conn.execute(
            """
            SELECT p.status
            FROM proposals AS p
            JOIN contacts AS ct ON ct.id = p.contact_id
            WHERE ct.phone = %s
            ORDER BY p.id
            """,
            (repeat_phone,),
        ).fetchall()
        assert [row["status"] for row in statuses] == ["expired", "pending"]


def test_a_rolled_back_save_keeps_no_confirmation(database_url):
    """The sentence is inserted in the write transaction. A failure removes it with the rows."""
    from app.worker.policy import plan_from_agent
    from app.worker.store import apply_plan, claim, load_inbound

    body = "Quero um orçamento para a minha casa."
    invented = "INVENTADO-ROLLBACK"
    phone = "+5511977810099"
    with connect(database_url) as conn:
        _seed(conn, body, phone=phone)
        conn.commit()
        job = claim(conn)
        assert job is not None
        state = load_inbound(conn, job["message_id"])
        plan = plan_from_agent(
            AgentResult(
                intent="sales_interest",
                reply=invented,
                language="pt",
                changes=(ProposedChange("move_stage", "proposal", None, state["message_id"], body),),
            ),
            open_deal=state["open_deal"],
            messages=state["messages"],
            stages=state["stages"],
            conversation_id=state["conversation_id"],
        )
        assert plan.compose_after_save is True
        assert plan.outbound is None
        try:
            with conn.transaction():
                apply_plan(conn, job, state, plan, [], language="pt")
                raise RuntimeError("mid-save")
        except RuntimeError as exc:
            assert str(exc) == "mid-save"
        _outbound, _mode, count = _out_mode(conn, phone)
        deals, proposals = _counts(conn, phone)
        assert count == 0
        assert deals == 0
        assert proposals == 0
        leaked = conn.execute(
            "SELECT count(*) AS n FROM messages WHERE body LIKE %s",
            ("%INVENTADO-ROLLBACK%",),
        ).fetchone()["n"]
        assert leaked == 0
        conn.rollback()


_MISSED = "A garantia é de 25 anos. registrei"
_ANSWER = "A garantia dos painéis é de 25 anos."


def test_a_sourced_change_signal_with_nothing_stored_drops_the_model_text(database_url):
    """Source plus registrei plus customer_request change, and a normal sourced answer."""
    import json

    from app.agent.graph import GraphAgent
    from contracts.interfaces import Passage

    missed_phone = "+5511977810201"
    answer_phone = "+5511977810202"
    routes = {
        missed_phone: (_MISSED, "change"),
        answer_phone: (_ANSWER, "none"),
    }
    cited: dict[str, int] = {}

    class _Search:
        def find(self, question, *, limit=5):
            return [Passage(cited["chunk"], "Warranty", "Term", _ANSWER, 0.9)]

    class _Model:
        def complete(self, messages):
            payload = json.loads(messages[-1]["content"])
            body = payload["customer_message"]
            reply, request = next(item for phone, item in routes.items() if phone and body in item)
            return json.dumps(
                {
                    "intent": "support",
                    "language": "pt",
                    "reply": reply,
                    "source_chunk_ids": [cited["chunk"]],
                    "customer_request": request,
                },
                ensure_ascii=False,
            )

    with connect(database_url) as conn:
        cited["chunk"] = _chunk(conn, _ANSWER)
        _seed(conn, _MISSED, phone=missed_phone)
        _seed(conn, _ANSWER, phone=answer_phone)
        conn.commit()
        assert _drain(conn, GraphAgent(_Model()), 4, search=_Search()) == 4
        missed, missed_mode, missed_count = _out_mode(conn, missed_phone)
        deals, proposals = _counts(conn, missed_phone)
        assert missed_count == 1
        assert missed["body"] == PT_HANDOFF
        assert _MISSED not in missed["body"]
        assert "registrei" not in missed["body"]
        assert missed_mode == "human"
        assert deals == 0
        assert proposals == 0
        answer, answer_mode, answer_count = _out_mode(conn, answer_phone)
        assert answer_count == 1
        assert answer["body"] == _ANSWER
        assert _sent_chunk_ids(conn, answer_phone) == [cited["chunk"]]
        assert answer_mode == "agent"


def test_a_sourced_claim_outside_the_list_is_blocked_and_calls_a_person(database_url):
    """Real source, explicit none, and a claim the frozen phrase list misses.

    The cited excerpt does not say "registrei", so the model text does not leave. The
    customer gets nothing, a fixed sentence or the excerpt itself, and a person is called.
    """
    import json

    from app.agent.graph import DONT_KNOW, GraphAgent
    from contracts.interfaces import Passage

    phone = "+5511977810203"
    cited: dict[str, int] = {}

    class _Search:
        def find(self, question, *, limit=5):
            return [Passage(cited["chunk"], "Warranty", "Term", _ANSWER, 0.9)]

    class _Model:
        def complete(self, messages):
            return json.dumps(
                {
                    "intent": "support",
                    "language": "pt",
                    "reply": _MISSED,
                    "source_chunk_ids": [cited["chunk"]],
                    "customer_request": "none",
                },
                ensure_ascii=False,
            )

    with connect(database_url) as conn:
        cited["chunk"] = _chunk(conn, _ANSWER)
        _seed(conn, "qual e a garantia dos paineis", phone=phone)
        conn.commit()
        assert _drain(conn, GraphAgent(_Model()), 2, search=_Search()) >= 1
        sent, sent_mode, sent_count = _out_mode(conn, phone)
        deals, proposals = _counts(conn, phone)
        assert sent_count <= 1
        if sent is not None:
            assert sent["status"] == "sent"
            assert sent["body"] in (PT_HANDOFF, DONT_KNOW["pt"], _ANSWER)
        assert sent_mode == "human"
        assert deals == 0
        assert proposals == 0


def test_a_missing_customer_request_calls_a_person(database_url):
    """Absent and null are not none. The fixed handoff sentence goes out, not the model text."""
    import json

    from app.agent.graph import GraphAgent
    from contracts.interfaces import Passage

    absent_body = "qual e a garantia do inversor"
    null_body = "qual e a garantia da estrutura"
    absent_phone = "+5511977810207"
    null_phone = "+5511977810208"
    field = {absent_body: "omit", null_body: None}

    class _Search:
        def find(self, question, *, limit=5):
            return [Passage(6, "Warranty", "Term", _ANSWER, 0.9)]

    class _Model:
        def complete(self, messages):
            payload = json.loads(messages[-1]["content"])
            body = payload["customer_message"]
            data = {
                "intent": "support",
                "language": "pt",
                "reply": _MISSED,
                "source_chunk_ids": [6],
            }
            if field[body] != "omit":
                data["customer_request"] = field[body]
            return json.dumps(data, ensure_ascii=False)

    with connect(database_url) as conn:
        _seed(conn, absent_body, phone=absent_phone)
        _seed(conn, null_body, phone=null_phone)
        conn.commit()
        assert _drain(conn, GraphAgent(_Model()), 4, search=_Search()) == 4
        for phone in (absent_phone, null_phone):
            outbound, mode, count = _out_mode(conn, phone)
            deals, proposals = _counts(conn, phone)
            assert count == 1
            assert outbound["body"] == PT_HANDOFF
            assert _MISSED not in outbound["body"]
            assert mode == "human"
            assert deals == 0
            assert proposals == 0


def test_customer_request_is_compared_with_what_was_stored_by_type(database_url):
    """Half a follow-up, and a named write, are compared with the rows of that type.

    none plus only a title calls a person and sends no model text.
    change plus only hours, with a proposal saved, sends the proposal sentence and the rest.
    change with no proposal, and a complete follow-up saved, sends the follow-up sentence and the rest.
    """
    import json

    from app.agent.graph import GraphAgent
    from contracts.interfaces import Passage

    title_body = "anote o assunto da ligacao de quinta"
    hours_body = "avalie o telhado da casa na semana que vem"
    full_body = "me retorne na quinta sobre os paineis"
    title_phone = "+5511977810204"
    hours_phone = "+5511977810205"
    full_phone = "+5511977810206"
    follow_partial = "Registrei o retorno para a equipe." + _REST_TEXT["pt"]
    routes = {
        title_body: {
            "intent": "support",
            "customer_request": "none",
            "follow_up_title": "Call",
        },
        hours_body: {
            "intent": "sales_interest",
            "customer_request": "change",
            "follow_up_in_hours": 4,
            "change": True,
        },
        full_body: {
            "intent": "sales_interest",
            "customer_request": "change",
            "follow_up_title": "Call",
            "follow_up_in_hours": 4,
        },
    }

    class _Search:
        def find(self, question, *, limit=5):
            return [Passage(6, "Warranty", "Term", _ANSWER, 0.9)]

    class _Model:
        def complete(self, messages):
            payload = json.loads(messages[-1]["content"])
            body = payload["customer_message"]
            spec = routes[body]
            turn = next(item for item in reversed(payload["history"]) if item["author"] == "customer")
            data = {
                "intent": spec["intent"],
                "language": "pt",
                "reply": _ANSWER,
                "source_chunk_ids": [6],
                "customer_request": spec["customer_request"],
            }
            if "follow_up_title" in spec:
                data["follow_up_title"] = spec["follow_up_title"]
            if "follow_up_in_hours" in spec:
                data["follow_up_in_hours"] = spec["follow_up_in_hours"]
            if spec.get("change"):
                data["changes"] = [
                    {
                        "action": "move_stage",
                        "stage_key": "proposal",
                        "evidence_message_id": turn["message_id"],
                        "evidence_quote": body,
                    }
                ]
            return json.dumps(data, ensure_ascii=False)

    with connect(database_url) as conn:
        _seed(conn, title_body, phone=title_phone)
        _seed(conn, hours_body, phone=hours_phone)
        _seed(conn, full_body, phone=full_phone)
        conn.commit()
        assert _drain(conn, GraphAgent(_Model()), 6, search=_Search()) == 6

        title_out, title_mode, title_count = _out_mode(conn, title_phone)
        title_deals, title_proposals = _counts(conn, title_phone)
        assert title_count == 1
        assert title_out["body"] == PT_HANDOFF
        assert _ANSWER not in title_out["body"]
        assert title_mode == "human"
        assert title_deals == 0
        assert title_proposals == 0
        assert _task_count(conn, title_phone) == 0

        hours_out, hours_mode, hours_count = _out_mode(conn, hours_phone)
        hours_deals, hours_proposals = _counts(conn, hours_phone)
        assert hours_count == 1
        assert hours_out["body"] == _ACK_TEXT["pt"] + _REST_TEXT["pt"]
        assert _ANSWER not in hours_out["body"]
        assert hours_mode == "human"
        assert hours_deals == 1
        assert hours_proposals == 1
        assert _stage_key(conn, hours_phone) == "new"
        assert _task_count(conn, hours_phone) == 0
        pending = conn.execute(
            """
            SELECT p.status
            FROM proposals AS p
            JOIN contacts AS ct ON ct.id = p.contact_id
            WHERE ct.phone = %s
            """,
            (hours_phone,),
        ).fetchone()["status"]
        assert pending == "pending"

        full_out, full_mode, full_count = _out_mode(conn, full_phone)
        full_deals, full_proposals = _counts(conn, full_phone)
        assert full_count == 1
        assert full_out["body"] == follow_partial
        assert _ANSWER not in full_out["body"]
        assert full_mode == "human"
        assert full_deals == 1
        assert full_proposals == 0
        assert _task_count(conn, full_phone) == 1


def test_half_a_follow_up_never_sends_the_model_text(database_url):
    """Title only, hours only, a blank title, and a half request next to a saved proposal.

    The path is the graph, the policy, the plan and the save. A complete follow-up on an
    open deal sends only the code sentence. The model text does not leave, and no deadline
    is invented.
    """
    import json

    from app.agent.graph import GraphAgent
    from contracts.interfaces import Passage

    leak = "Atendemos das 9h às 18h. Vamos te ligar amanhã, já está na agenda da equipe."
    marked = "Atendemos das 9h às 18h. Seu retorno ficou marcado para amanhã."
    noted = "Atendemos das 9h às 18h. Já anotei o seu retorno."
    plain = "Atendemos das 9h às 18h."
    follow = "Registrei o retorno para a equipe."
    title_body = "qual o horario de atendimento"
    hours_body = "voces atendem no sabado"
    blank_body = "o escritorio abre cedo"
    partial_body = "mova o card desta casa para a etapa de proposta"
    complete_body = "me conta o horario de funcionamento"
    title_phone = "+5511977810211"
    hours_phone = "+5511977810212"
    blank_phone = "+5511977810213"
    partial_phone = "+5511977810214"
    complete_phone = "+5511977810215"
    routes = {
        title_body: {"reply": leak, "follow_up_title": "Call"},
        hours_body: {"reply": marked, "follow_up_in_hours": 24},
        blank_body: {"reply": noted, "follow_up_title": "", "follow_up_in_hours": 24},
        partial_body: {"reply": leak, "follow_up_title": "Call", "change": True},
        complete_body: {
            "reply": plain,
            "follow_up_title": "Call",
            "follow_up_in_hours": 24,
            "intent": "support",
        },
    }

    cited: dict[str, int] = {}

    class _Search:
        def find(self, question, *, limit=5):
            return [Passage(cited["chunk"], "Opening hours", "Customer service", plain, 0.9)]

    class _Model:
        def complete(self, messages):
            payload = json.loads(messages[-1]["content"])
            body = payload["customer_message"]
            spec = routes[body]
            turn = next(item for item in reversed(payload["history"]) if item["author"] == "customer")
            data = {
                "intent": "sales_interest" if spec.get("change") else "support",
                "language": "pt",
                "reply": spec["reply"],
                "source_chunk_ids": [cited["chunk"]],
                "customer_request": "none",
            }
            if "follow_up_title" in spec:
                data["follow_up_title"] = spec["follow_up_title"]
            if "follow_up_in_hours" in spec:
                data["follow_up_in_hours"] = spec["follow_up_in_hours"]
            if spec.get("change"):
                data["changes"] = [
                    {
                        "action": "move_stage",
                        "stage_key": "proposal",
                        "evidence_message_id": turn["message_id"],
                        "evidence_quote": body,
                    }
                ]
            return json.dumps(data, ensure_ascii=False)

    with connect(database_url) as conn:
        cited["chunk"] = _chunk(conn, plain)
        _seed(conn, title_body, phone=title_phone)
        _seed(conn, hours_body, phone=hours_phone)
        _seed(conn, blank_body, phone=blank_phone)
        _seed(conn, partial_body, phone=partial_phone)
        contact, _conversation, _message, _job = _seed(conn, complete_body, phone=complete_phone)
        stage_new = conn.execute("SELECT id FROM stages WHERE key = 'new'").fetchone()["id"]
        conn.execute(
            """
            INSERT INTO deals (contact_id, title, stage_id, position)
            VALUES (%s, 'Open deal', %s, 1)
            """,
            (contact, stage_new),
        )
        conn.commit()
        assert _drain(conn, GraphAgent(_Model()), 10, search=_Search()) == 10

        for phone, spoken in (
            (title_phone, leak),
            (hours_phone, marked),
            (blank_phone, noted),
        ):
            outbound, mode, count = _out_mode(conn, phone)
            deals, proposals = _counts(conn, phone)
            assert count == 1
            assert outbound["body"] == PT_HANDOFF
            assert spoken not in outbound["body"]
            assert "amanhã" not in outbound["body"]
            assert mode == "human"
            assert deals == 0
            assert proposals == 0
            assert _task_count(conn, phone) == 0

        partial_out, partial_mode, partial_count = _out_mode(conn, partial_phone)
        _partial_deals, partial_proposals = _counts(conn, partial_phone)
        assert partial_count == 1
        assert partial_out["body"] == _ACK_TEXT["pt"] + _REST_TEXT["pt"]
        assert leak not in partial_out["body"]
        assert partial_mode == "human"
        assert partial_proposals == 1
        assert _task_count(conn, partial_phone) == 0
        assert _stage_key(conn, partial_phone) == "new"

        complete_out, complete_mode, complete_count = _out_mode(conn, complete_phone)
        complete_deals, complete_proposals = _counts(conn, complete_phone)
        assert complete_count == 1
        assert complete_out["body"] == follow
        assert plain not in complete_out["body"]
        assert "amanhã" not in complete_out["body"]
        assert complete_mode == "agent"
        assert complete_deals == 1
        assert complete_proposals == 0
        assert _task_count(conn, complete_phone) == 1
        stored = conn.execute(
            """
            SELECT t.title
            FROM tasks AS t
            JOIN deals AS d ON d.id = t.deal_id
            JOIN contacts AS ct ON ct.id = d.contact_id
            WHERE ct.phone = %s
            """,
            (complete_phone,),
        ).fetchone()
        assert stored["title"] == "Call"


def _expire_inbound_lock(conn, job_id: int, mark: str) -> None:
    """Worker died after arrival and before the inbound job committed."""
    conn.execute(
        """
        UPDATE jobs
        SET status = 'running',
            attempts = 1,
            locked_at = clock_timestamp() - interval '5 minutes',
            last_error = %s
        WHERE id = %s
        """,
        (mark, job_id),
    )


def _stuck_send_stays_unsent(conn, sender, conversation_id: int, mark: str) -> None:
    """An expired send lock is not another delivery."""
    ghost = conn.execute(
        """
        INSERT INTO messages (conversation_id, direction, author, body, status)
        VALUES (%s, 'out', 'agent', 'envio incerto', 'queued')
        RETURNING id
        """,
        (conversation_id,),
    ).fetchone()
    conn.execute(
        """
        INSERT INTO jobs (kind, message_id, status, locked_at, attempts, last_error)
        VALUES (
            'send_message', %s, 'running',
            clock_timestamp() - interval '5 minutes', 1, %s
        )
        """,
        (ghost["id"], mark),
    )
    conn.commit()
    before = list(sender.sent)
    idle = Scripted([AgentResult(intent="sales_interest", reply="oferta")])
    assert _run(conn, idle, sender) is False
    job = conn.execute(
        "SELECT status FROM jobs WHERE message_id = %s",
        (ghost["id"],),
    ).fetchone()
    message = conn.execute(
        "SELECT status FROM messages WHERE id = %s",
        (ghost["id"],),
    ).fetchone()
    assert job["status"] == "dead"
    assert message["status"] == "failed"
    assert sender.sent == before


def test_opt_out_resume_after_expired_lock_sends_one_confirmation(database_url):
    """The contact is already out. The expired lock must still confirm once."""
    from app.worker.policy import CONFIRM_MARK, resume_inbound_note
    from app.worker.store import sweep

    phone = "+5511999990101"
    with connect(database_url) as conn:
        contact, conversation, _message, job = _seed(conn, "parar", opted=True, phone=phone)
        _expire_inbound_lock(conn, job, CONFIRM_MARK)
        conn.commit()
        with conn.transaction():
            sweep(conn, SETTINGS)
        resumed = conn.execute(
            "SELECT status, last_error, attempts FROM jobs WHERE id = %s",
            (job,),
        ).fetchone()
        assert resumed["status"] == "queued"
        assert resumed["attempts"] == 1
        assert resumed["last_error"] == resume_inbound_note(CONFIRM_MARK)
        conn.commit()

        agent = Scripted([AgentResult(intent="sales_interest", reply="oferta")])
        sender = LocalSender()
        assert _run(conn, agent, sender) is True
        assert agent.calls == 0
        queued = conn.execute(
            "SELECT id, body, status FROM messages WHERE direction = 'out'"
        ).fetchall()
        assert len(queued) == 1
        assert queued[0]["status"] == "queued"
        assert queued[0]["body"] == "Certo. Você não vai receber mais mensagens."
        assert _run(conn, agent, sender) is True
        assert [item["body"] for item in sender.sent] == [queued[0]["body"]]
        sent = conn.execute(
            "SELECT status FROM messages WHERE id = %s",
            (queued[0]["id"],),
        ).fetchone()
        contact_row = conn.execute(
            "SELECT opted_out_at FROM contacts WHERE id = %s",
            (contact,),
        ).fetchone()
        mode = conn.execute(
            "SELECT mode FROM conversations WHERE id = %s",
            (conversation,),
        ).fetchone()
        assert sent["status"] == "sent"
        assert contact_row["opted_out_at"] is not None
        assert mode["mode"] == "agent"
        assert conn.execute(
            "SELECT count(*) AS n FROM messages WHERE direction = 'out' AND status = 'sent'"
        ).fetchone()["n"] == 1
        _stuck_send_stays_unsent(conn, sender, conversation, CONFIRM_MARK)
        assert conn.execute(
            "SELECT count(*) AS n FROM messages WHERE direction = 'out' AND status = 'sent'"
        ).fetchone()["n"] == 1


def test_attendant_resume_after_expired_lock_sends_one_notice(database_url):
    """A person already holds the chat. The expired lock must still notify once."""
    from app.worker.policy import NOTICE_MARK, resume_inbound_note
    from app.worker.store import sweep

    phone = "+5511999990102"
    body = "quero falar com um atendente"

    def rule(text: str):
        if text == body:
            return "human_handoff"
        return None

    with connect(database_url) as conn:
        contact, conversation, _message, job = _seed(conn, body, mode="human", phone=phone)
        _expire_inbound_lock(conn, job, NOTICE_MARK)
        conn.commit()
        with conn.transaction():
            sweep(conn, SETTINGS)
        resumed = conn.execute(
            "SELECT status, last_error, attempts FROM jobs WHERE id = %s",
            (job,),
        ).fetchone()
        assert resumed["status"] == "queued"
        assert resumed["attempts"] == 1
        assert resumed["last_error"] == resume_inbound_note(NOTICE_MARK)
        conn.commit()

        agent = Scripted([AgentResult(intent="sales_interest", reply="oferta")])
        sender = LocalSender()
        assert _run(conn, agent, sender, rule=rule) is True
        assert agent.calls == 0
        queued = conn.execute(
            "SELECT id, body, status FROM messages WHERE direction = 'out'"
        ).fetchall()
        assert len(queued) == 1
        assert queued[0]["status"] == "queued"
        assert queued[0]["body"] == "Uma pessoa da equipe vai atender."
        assert _run(conn, agent, sender, rule=rule) is True
        assert [item["body"] for item in sender.sent] == [queued[0]["body"]]
        sent = conn.execute(
            "SELECT status FROM messages WHERE id = %s",
            (queued[0]["id"],),
        ).fetchone()
        contact_row = conn.execute(
            "SELECT opted_out_at FROM contacts WHERE id = %s",
            (contact,),
        ).fetchone()
        mode = conn.execute(
            "SELECT mode FROM conversations WHERE id = %s",
            (conversation,),
        ).fetchone()
        assert sent["status"] == "sent"
        assert contact_row["opted_out_at"] is None
        assert mode["mode"] == "human"
        assert conn.execute(
            "SELECT count(*) AS n FROM messages WHERE direction = 'out' AND status = 'sent'"
        ).fetchone()["n"] == 1
        _stuck_send_stays_unsent(conn, sender, conversation, NOTICE_MARK)
        assert conn.execute(
            "SELECT count(*) AS n FROM messages WHERE direction = 'out' AND status = 'sent'"
        ).fetchone()["n"] == 1


def _people(conn) -> list[dict]:
    return conn.execute(
        """
        SELECT phone, wa_user_id, opted_out_at, mode
        FROM contacts AS ct
        JOIN conversations AS c ON c.contact_id = ct.id
        ORDER BY ct.id
        """
    ).fetchall()


def _drain_real(conn, sender) -> int:
    from app.rules import fixed_rule

    agent = Scripted([AgentResult(intent="sales_interest", reply="oferta")] * 8)
    worked = 0
    while _run(conn, agent, sender, rule=fixed_rule):
        worked += 1
        assert worked <= 8
        assert agent.calls == 0
    return worked


def test_split_identity_opt_out_leaves_both_people_and_sends_nothing(database_url, monkeypatch):
    """Arrival through the worker: two people stay apart, with no automatic text."""
    from app.inbound.parse import Inbound
    from app.inbound.store import store_messages

    monkeypatch.setenv("DATABASE_URL", database_url)
    phone = "+5511987600091"
    user = "usr.outro"
    with connect(database_url) as conn:
        phone_id = conn.execute(
            "INSERT INTO contacts (phone, name) VALUES (%s, 'Avery') RETURNING id",
            (phone,),
        ).fetchone()["id"]
        user_id = conn.execute(
            "INSERT INTO contacts (wa_user_id, name) VALUES (%s, 'Ben') RETURNING id",
            (user,),
        ).fetchone()["id"]
        conn.execute(
            "INSERT INTO conversations (contact_id) VALUES (%s), (%s)",
            (phone_id, user_id),
        )
        conn.commit()
        assert store_messages([Inbound("wamid.split", phone, user, "Avery", "Parar!", False)]) == 1
        sender = LocalSender()
        assert _drain_real(conn, sender) >= 1
        rows = _people(conn)
        assert len(rows) == 2
        assert rows[0]["phone"] == phone
        assert rows[0]["wa_user_id"] is None
        assert rows[0]["opted_out_at"] is None
        assert rows[0]["mode"] == "human"
        assert rows[1]["phone"] is None
        assert rows[1]["wa_user_id"] == user
        assert rows[1]["opted_out_at"] is None
        assert sender.sent == []
        assert conn.execute(
            "SELECT count(*) AS n FROM messages WHERE direction = 'out'"
        ).fetchone()["n"] == 0


def test_split_identity_keeps_an_opt_out_that_already_happened(database_url, monkeypatch):
    """One person already left. The clash does not clear that, nor unsubscribe the other."""
    from app.inbound.parse import Inbound
    from app.inbound.store import store_messages

    monkeypatch.setenv("DATABASE_URL", database_url)
    phone = "+5511987600092"
    user = "usr.saiu"
    with connect(database_url) as conn:
        phone_id = conn.execute(
            """
            INSERT INTO contacts (phone, name, opted_out_at)
            VALUES (%s, 'Avery', clock_timestamp())
            RETURNING id
            """,
            (phone,),
        ).fetchone()["id"]
        user_id = conn.execute(
            "INSERT INTO contacts (wa_user_id, name) VALUES (%s, 'Ben') RETURNING id",
            (user,),
        ).fetchone()["id"]
        conn.execute(
            "INSERT INTO conversations (contact_id, mode) VALUES (%s, 'agent'), (%s, 'agent')",
            (phone_id, user_id),
        )
        conn.commit()
        assert store_messages([Inbound("wamid.kept", phone, user, "Avery", "Parar!", False)]) == 1
        sender = LocalSender()
        _drain_real(conn, sender)
        rows = _people(conn)
        assert rows[0]["opted_out_at"] is not None
        assert rows[0]["mode"] == "human"
        assert rows[0]["wa_user_id"] is None
        assert rows[1]["opted_out_at"] is None
        assert rows[1]["phone"] is None
        assert sender.sent == []
        assert conn.execute(
            "SELECT count(*) AS n FROM messages WHERE direction = 'out'"
        ).fetchone()["n"] == 0


def test_plain_opt_out_still_confirms_once_and_a_later_message_stays_out(database_url, monkeypatch):
    """No identity clash: the exit sticks, one confirmation, and a later text adds none."""
    from app.inbound.parse import Inbound
    from app.inbound.store import store_messages

    monkeypatch.setenv("DATABASE_URL", database_url)
    phone = "+5511987600093"
    with connect(database_url) as conn:
        assert store_messages([Inbound("wamid.out", phone, None, "Avery", "Parar!", False)]) == 1
        sender = LocalSender()
        _drain_real(conn, sender)
        assert [item["body"] for item in sender.sent] == [
            "Certo. Você não vai receber mais mensagens."
        ]
        row = _people(conn)[0]
        assert row["opted_out_at"] is not None
        assert row["mode"] == "agent"
        assert store_messages(
            [Inbound("wamid.later", phone, None, "Avery", "quanto custa o plano?", False)]
        ) == 1
        _drain_real(conn, sender)
        again = _people(conn)[0]
        assert again["opted_out_at"] is not None
        assert again["mode"] == "human"
        assert [item["body"] for item in sender.sent] == [
            "Certo. Você não vai receber mais mensagens."
        ]
        assert conn.execute(
            "SELECT count(*) AS n FROM messages WHERE direction = 'out'"
        ).fetchone()["n"] == 1


def test_conflict_survives_a_return_to_the_agent_and_an_expired_lock(database_url, monkeypatch):
    """Admin database. The clash stays after mode goes back to agent and the lock dies."""
    from app.inbound.parse import Inbound
    from app.inbound.store import store_messages
    from app.worker.policy import CONFLICT_MARK, resume_inbound_note
    from app.worker.store import sweep

    monkeypatch.setenv("DATABASE_URL", database_url)
    cases = (
        ("+5511987600094", "usr.volta", "Parar!", "wamid.r1.out"),
        ("+5511987600095", "usr.aviso", "quero falar com um atendente", "wamid.r1.human"),
    )
    with connect(database_url) as conn:
        for phone, user, body, provider in cases:
            phone_id = conn.execute(
                "INSERT INTO contacts (phone, name) VALUES (%s, 'Avery') RETURNING id",
                (phone,),
            ).fetchone()["id"]
            user_id = conn.execute(
                "INSERT INTO contacts (wa_user_id, name) VALUES (%s, 'Ben') RETURNING id",
                (user,),
            ).fetchone()["id"]
            conn.execute(
                "INSERT INTO conversations (contact_id) VALUES (%s), (%s)",
                (phone_id, user_id),
            )
            conn.commit()
            assert store_messages([Inbound(provider, phone, user, "Avery", body, False)]) == 1
            job = conn.execute(
                """
                SELECT j.id, j.last_error
                FROM jobs AS j
                JOIN messages AS m ON m.id = j.message_id
                WHERE m.body = %s AND j.kind = 'process_inbound'
                """,
                (body,),
            ).fetchone()
            assert job["last_error"] == CONFLICT_MARK
            conn.execute(
                "UPDATE conversations SET mode = 'agent' WHERE contact_id = %s",
                (phone_id,),
            )
            conn.execute(
                """
                UPDATE jobs
                SET status = 'running',
                    attempts = 1,
                    locked_at = clock_timestamp() - interval '5 minutes'
                WHERE id = %s
                """,
                (job["id"],),
            )
            conn.commit()
            with conn.transaction():
                sweep(conn, SETTINGS)
            resumed = conn.execute(
                "SELECT status, last_error FROM jobs WHERE id = %s",
                (job["id"],),
            ).fetchone()
            assert resumed["status"] == "queued"
            assert resumed["last_error"] == resume_inbound_note(CONFLICT_MARK)
            conn.commit()
        sender = LocalSender()
        _drain_real(conn, sender)
        rows = _people(conn)
        assert len(rows) == 4
        assert sender.sent == []
        assert conn.execute(
            "SELECT count(*) AS n FROM messages WHERE direction = 'out'"
        ).fetchone()["n"] == 0
        for row in rows:
            if row["phone"] is not None:
                assert row["wa_user_id"] is None
                assert row["opted_out_at"] is None
                assert row["mode"] == "human"
            else:
                assert row["opted_out_at"] is None
                assert row["phone"] is None
