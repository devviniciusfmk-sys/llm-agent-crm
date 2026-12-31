"""DEMO data for the fictional Sol do Pampa. Everything here is invented.

python -m demo.seed.seed           index the documents and fill an empty database
python -m demo.seed.seed --reset   replace the demo data now (users and sessions stay)
python -m demo.seed.seed --daily   reset once a day at RESET_HOUR_UTC, forever
"""
from __future__ import annotations

import os
import random
import secrets
import sys
import time
from datetime import UTC, datetime, timedelta

import psycopg
from psycopg.types.json import Jsonb

from app.db.passwords import hash_password
from app.search.index import sync_database

# The contact of the walkthrough in the README. The smoke test writes as this person.
SCRIPT_PHONE = "+5553999990000"
SCRIPT_NAME = "Cliente DEMO"

USERS = (
    ("marta@demo.test", "Marta", "manager"),
    ("ana@demo.test", "Ana", "seller"),
    ("bruno@demo.test", "Bruno", "seller"),
)
FIRST = ("Alice", "Breno", "Carla", "Davi", "Elisa", "Fábio", "Gisele", "Heitor", "Iara", "Joel")
LAST = ("Azevedo", "Brum", "Couto", "Duarte")
PRODUCTS = ("Sistema residencial", "Sistema comercial", "Ampliação", "Manutenção anual")
TASK_TITLE = "Retornar contato"
STAGES = ("new",) * 12 + ("qualifying",) * 10 + ("proposal",) * 8 + ("negotiation",) * 5 + (
    "won",
) * 2 + ("lost",) * 2
TALKS = (
    ("Oi, vocês instalam em telhado de zinco?", "Olá! Vou passar para a equipe conferir o seu telhado."),
    ("Quero um orçamento para a minha casa.", "Claro. Pode me contar o valor médio da conta de luz?"),
    ("Minha conta vem perto de 450 reais.", "Obrigado, anotei para o orçamento."),
    ("Dá para financiar?", "Vou pedir para uma pessoa da equipe explicar as opções."),
)
BUSINESS_TABLES = (
    "jobs, tasks, deal_events, proposals, deals, messages, conversations, contacts"
)


def demo_people() -> list[tuple[str, str, str]]:
    """The walkthrough contact, then one invented person for each other seeded card."""
    generated = [f"{first} {last}" for last in LAST for first in FIRST]
    people = [(SCRIPT_NAME, SCRIPT_PHONE, "qualifying")]
    people += [
        (name, f"+55539000{i:05d}", stage)
        for i, (name, stage) in enumerate(zip(generated, STAGES, strict=False), start=1)
    ]
    return people[:40]


def seeded_person_names() -> frozenset[str]:
    """Names written by the seed. The header badge already says this is a demo."""
    return frozenset(
        {name for name, _phone, _stage in demo_people()}
        | {name for _email, name, _role in USERS}
    )


def seeded_card_titles() -> frozenset[str]:
    """Titles the seed writes on cards. The header badge already says this is a demo."""
    return frozenset(PRODUCTS)


def card_value(rng: random.Random) -> int:
    """Invented price in cents, including a card that starts in Novo."""
    return rng.randrange(8, 61) * 100_000


def seed_users(conn: psycopg.Connection) -> None:
    """Creates the missing users. The password is chosen by the operator or drawn once."""
    existing = {row[0] for row in conn.execute("SELECT lower(email) FROM users")}
    missing = [user for user in USERS if user[0] not in existing]
    if not missing:
        return
    password = os.environ.get("DEMO_PASSWORD")
    if not password:
        password = secrets.token_urlsafe(9)
        print(f"DEMO password for {', '.join(u[0] for u in missing)}: {password}", flush=True)
    for email, name, role in missing:
        conn.execute(
            "INSERT INTO users (email, name, password_hash, role) VALUES (%s, %s, %s, %s)",
            (email, name, hash_password(password), role),
        )


def seed_business(conn: psycopg.Connection) -> None:
    """40 deals and 12 conversations, the same on every run, dated relative to now."""
    rng = random.Random(2026)
    now = datetime.now(UTC)
    users = dict(conn.execute("SELECT lower(email), id FROM users").fetchall())
    sellers = (users["ana@demo.test"], users["bruno@demo.test"])
    stages = dict(conn.execute("SELECT key, id FROM stages").fetchall())
    people = demo_people()

    for index, (name, phone, stage) in enumerate(people):
        owner = sellers[index % 2]
        entered = now - timedelta(days=rng.randrange(0, 15), hours=rng.randrange(0, 24))
        value = card_value(rng)
        contact_id = _one(
            conn, "INSERT INTO contacts (name, phone) VALUES (%s, %s) RETURNING id", (name, phone)
        )
        title = PRODUCTS[index % len(PRODUCTS)]
        deal_id = _one(
            conn,
            """INSERT INTO deals (contact_id, title, value_cents, stage_id, position, owner_id,
                                  stage_entered_at, created_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (contact_id, title, value, stages[stage], (index + 1) * 1000, owner, entered, entered),
        )
        conn.execute(
            """INSERT INTO deal_events (deal_id, actor, action, after, created_at)
               VALUES (%s, 'system', 'created', %s, %s)""",
            (deal_id, Jsonb({"stage_id": stages[stage], "value_cents": value}), entered),
        )
        if index and index % 4 == 0:
            conn.execute(
                """INSERT INTO tasks (deal_id, title, due_at, created_by, user_id)
                   VALUES (%s, %s, %s, 'user', %s)""",
                (deal_id, TASK_TITLE, now + timedelta(days=rng.randrange(-2, 5)), owner),
            )
        if 1 <= index <= 12:
            _conversation(conn, now, rng, index, contact_id, deal_id, stages)


def _conversation(conn, now, rng, index, contact_id, deal_id, stages) -> None:
    question, answer = TALKS[index % len(TALKS)]
    # Some are older than the 24 hour window, so the screen has both cases.
    asked = now - timedelta(hours=rng.randrange(1, 48))
    conversation_id = _one(
        conn,
        "INSERT INTO conversations (contact_id, last_inbound_at) VALUES (%s, %s) RETURNING id",
        (contact_id, asked),
    )
    message_id = _one(
        conn,
        """INSERT INTO messages (conversation_id, direction, author, body, status, created_at)
           VALUES (%s, 'in', 'customer', %s, 'received', %s) RETURNING id""",
        (conversation_id, question, asked),
    )
    conn.execute(
        """INSERT INTO messages (conversation_id, direction, author, body, status, created_at)
           VALUES (%s, 'out', 'agent', %s, 'sent', %s)""",
        (conversation_id, answer, asked + timedelta(minutes=1)),
    )
    row = conn.execute("SELECT stage_id, version FROM deals WHERE id = %s", (deal_id,)).fetchone()
    # A few proposals wait for approval, only for requests of a quote on an early deal.
    if "orçamento" in question and row[0] in (stages["new"], stages["qualifying"]):
        conn.execute(
            """INSERT INTO proposals (contact_id, deal_id, deal_version, conversation_id,
                   evidence_message_id, evidence_quote, action, before, after)
               VALUES (%s, %s, %s, %s, %s, %s, 'move_stage', %s, %s)""",
            (contact_id, deal_id, row[1], conversation_id, message_id, question,
             Jsonb({"stage_id": row[0]}), Jsonb({"stage_id": stages["proposal"]})),
        )


def _one(conn: psycopg.Connection, sql: str, params: tuple) -> int:
    return conn.execute(sql, params).fetchone()[0]


def run(database_url: str, *, reset: bool) -> None:
    sync_database(database_url)  # creates the schema when missing, then loads the documents
    with psycopg.connect(database_url) as conn:  # one transaction: all or nothing
        seed_users(conn)
        if reset:
            # TRUNCATE passes the append-only trigger of deal_events. Ids keep growing, so an
            # open tab cannot act on a new record with an old id.
            conn.execute(f"TRUNCATE {BUSINESS_TABLES}")
        if conn.execute("SELECT 1 FROM contacts LIMIT 1").fetchone() is None:
            seed_business(conn)


def next_reset(now: datetime, hour: int) -> datetime:
    target = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    return target if target > now else target + timedelta(days=1)


def reset_hour(text: str) -> int:
    """RESET_HOUR_UTC as an hour from 0 to 23, checked before anything is scheduled."""
    digits = text.strip()
    if digits.isascii() and digits.isdigit():
        # int() refuses very long strings, leading zeros included.
        number = digits.lstrip("0") or "0"
        if len(number) <= 2 and int(number) <= 23:
            return int(number)
    shown = repr(text) if len(text) <= 20 else f"{len(text)} characters"
    raise SystemExit(f"RESET_HOUR_UTC must be a whole hour from 0 to 23, got {shown}")


def main(argv: list[str]) -> None:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("DATABASE_URL is required")
    if "--daily" not in argv:
        run(url, reset="--reset" in argv)
        return
    hour = reset_hour(os.environ.get("RESET_HOUR_UTC", "6"))
    while True:
        now = datetime.now(UTC)
        time.sleep((next_reset(now, hour) - now).total_seconds())
        run(url, reset=True)
        print("DEMO data reset", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
