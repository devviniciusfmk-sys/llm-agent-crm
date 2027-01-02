"""Check the shared catalog against the full database before and after the daily reset."""

import secrets

import psycopg

from demo.seed.seed import run
from demo.seed.workspace import CATALOG, PHONES, SCRIPT_PHONE, USERS


def test_example_solar_workspace(database_url, monkeypatch):
    monkeypatch.setenv("DEMO_PASSWORD", secrets.token_urlsafe())
    for reset in (False, True):
        run(database_url, reset=reset)
        with psycopg.connect(database_url) as conn:
            rows = conn.execute("SELECT email, name, role FROM users").fetchall()
            assert sorted(rows) == sorted(USERS)
            assert conn.execute("SELECT count(*) FROM tasks").fetchone() == (14,)
            assert conn.execute("SELECT count(*) FROM conversations").fetchone() == (12,)
            assert conn.execute("SELECT count(*) FROM jobs").fetchone() == (0,)
            assert conn.execute(
                "SELECT count(*) FROM kb_documents WHERE active AND lang = 'en'"
            ).fetchone() == (6,)
            deals = conn.execute(
                """SELECT c.name, c.phone, d.title, d.value_cents, d.currency, s.key, u.email
                   FROM deals d JOIN contacts c ON c.id = d.contact_id
                   JOIN stages s ON s.id = d.stage_id JOIN users u ON u.id = d.owner_id
                   ORDER BY d.position"""
            ).fetchall()
            assert deals == [
                (name, PHONES[i], title, price * 100, "USD", CATALOG["stages"][stage - 1]["key"],
                 USERS[owner - 1][0])
                for i, (name, title, price, stage, owner, _) in enumerate(CATALOG["cards"], 1)
            ]
            assert conn.execute(
                """SELECT 1 FROM conversations v JOIN contacts c ON c.id = v.contact_id
                   WHERE c.phone = %s""", (SCRIPT_PHONE,)
            ).fetchone() is None
            messages = conn.execute(
                """SELECT m.author, m.body, m.sources FROM messages m
                   JOIN conversations v ON v.id = m.conversation_id
                   JOIN contacts c ON c.id = v.contact_id WHERE c.phone = %s ORDER BY m.id""",
                ("+16085550100",),
            ).fetchall()
            assert [(a, b) for a, b, _ in messages] == [
                (row[0], row[2]) for row in CATALOG["quoteConversation"]
            ]
            citations = [source for _, _, sources in messages for source in sources]
            assert len(citations) == 2
            for citation in citations:
                assert conn.execute(
                    "SELECT body FROM kb_chunks WHERE id = %s", (citation["chunk_id"],)
                ).fetchone() == (citation["quote"],)
            proposals = conn.execute(
                """SELECT p.evidence_quote, m.body FROM proposals p
                   JOIN messages m ON m.id = p.evidence_message_id
                   WHERE p.status = 'pending' AND m.author = 'customer'"""
            ).fetchall()
            assert sorted(q for q, _ in proposals) == sorted(s[2] for s in CATALOG["suggestions"])
            assert all(quote in body for quote, body in proposals)
