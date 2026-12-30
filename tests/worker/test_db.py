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
        VALUES (%s, 'Ana', CASE WHEN %s THEN clock_timestamp() ELSE NULL END)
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
        VALUES ('garantia', 'Garantia', 'pt', 1)
        RETURNING id
        """
    ).fetchone()
    row = conn.execute(
        """
        INSERT INTO kb_chunks (document_id, ordinal, heading, body, embedding)
        VALUES (%s, 1, 'Prazo', %s, %s::vector)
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
    assert any("garantia" in hit.body.lower() for hit in found)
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
                            "stage_key": "arquivo",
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


def test_sales_interest_creates_one_deal_reply_and_source(database_url):
    agent = Scripted([
        AgentResult(
            intent="sales_interest",
            reply="A garantia cobre 25 anos.",
            source_chunk_ids=(1, 99),
            changes=(ProposedChange("move_stage", "proposal", None, 1, "garantia cobre"),),
            follow_up_title="Ligar",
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
            follow_up_title="Ligar",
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
        assert outbound["sources"][0]["chunk_id"] == chunk_id
        assert outbound["sources"][0]["document_title"] == "Garantia"
        assert chunk_body.startswith(outbound["sources"][0]["quote"])
        assert len(outbound["sources"]) == 1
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
            VALUES (%s, 'Antigo', %s, 1, clock_timestamp() - interval '2 days')
            """,
            (contact, stage_new),
        )
        newer = conn.execute(
            """
            INSERT INTO deals (contact_id, title, stage_id, position, created_at)
            VALUES (%s, 'Novo', %s, 2, clock_timestamp() - interval '1 day')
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


def test_opt_out_stays_silent_and_stuck_send_is_not_retried(database_url):
    with connect(database_url) as conn:
        _seed(conn, "parar")
        conn.commit()
        agent = Scripted([AgentResult(intent="sales_interest", reply="oferta")])
        sender = LocalSender()
        assert _run(conn, agent, sender) is True
        contact = conn.execute("SELECT opted_out_at FROM contacts").fetchone()
        mode = conn.execute("SELECT mode FROM conversations").fetchone()
        assert contact["opted_out_at"] is not None
        assert mode["mode"] == "agent"
        assert sender.sent == []
        assert conn.execute("SELECT count(*) AS n FROM messages WHERE direction = 'out'").fetchone()["n"] == 0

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
        assert sender.sent == []
        still_out = conn.execute("SELECT opted_out_at FROM contacts").fetchone()
        later = conn.execute("SELECT mode FROM conversations").fetchone()
        assert still_out["opted_out_at"] is not None
        assert later["mode"] == "human"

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
            "SELECT status, last_error FROM jobs WHERE kind = 'send_message'"
        ).fetchone()
        message = conn.execute(
            "SELECT status FROM messages WHERE id = %s",
            (outbound["id"],),
        ).fetchone()
        assert job["status"] == "dead"
        assert message["status"] == "failed"
        assert sender.sent == []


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
