"""DEMO data for the fictional Example Solar. Everything here is invented.

python -m demo.seed.seed           index the documents and fill an empty database
python -m demo.seed.seed --reset   replace the demo data now (users and sessions stay)
python -m demo.seed.seed --daily   reset once a day at RESET_HOUR_UTC, forever
"""
from __future__ import annotations

import os
import secrets
import sys
import time
from datetime import UTC, datetime, timedelta

import psycopg
from psycopg.types.json import Jsonb

from app.db.passwords import hash_password
from app.search.index import sync_database
from demo.seed.workspace import CATALOG, CHATS, PHONES, STAGES, USERS, local_time, thread

BUSINESS_TABLES = "jobs, tasks, deal_events, proposals, deals, messages, conversations, contacts"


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
    """Rebuild the browser workspace with real database keys and relative timestamps."""
    now = datetime.now(UTC)
    accounts = dict(conn.execute("SELECT lower(email), id FROM users").fetchall())
    owners = {i: accounts[email] for i, (email, _, _) in enumerate(USERS, 1)}
    keys = dict(conn.execute("SELECT key, id FROM stages").fetchall())
    stages = {i: keys[key] for i, key in STAGES.items()}
    source = dict(CATALOG["financing"])
    source["chunk_id"] = _one(
        conn,
        """SELECT c.id FROM kb_chunks c JOIN kb_documents d ON d.id = c.document_id
           WHERE d.active AND d.title = %s AND c.body = %s""",
        (source["document_title"], source["quote"]),
    )
    for card, (name, title, price, stage, seller, days) in enumerate(CATALOG["cards"], 1):
        owner = owners[seller]
        entered = now - timedelta(days=days, hours=3)
        contact = _one(
            conn, "INSERT INTO contacts (name, phone) VALUES (%s, %s) RETURNING id",
            (name, PHONES[card]),
        )
        deal = _one(
            conn,
            """INSERT INTO deals (contact_id, title, value_cents, currency, stage_id, position,
                                  owner_id, stage_entered_at, created_at)
               VALUES (%s, %s, %s, 'USD', %s, %s, %s, %s, %s) RETURNING id""",
            (contact, title, price * 100, stages[stage], card * 1000, owner, entered, entered),
        )
        conn.execute(
            """INSERT INTO deal_events (deal_id, actor, action, after, created_at)
               VALUES (%s, 'system', 'created', %s, %s)""",
            (deal, Jsonb({"stage_id": stages[stage], "value_cents": price * 100}), entered),
        )
        for target, stamp, task in CATALOG["tasks"]:
            if target == card:
                conn.execute(
                    """INSERT INTO tasks (deal_id, title, due_at, created_by, user_id)
                       VALUES (%s, %s, %s, 'user', %s)""",
                    (deal, task, local_time(stamp, now), owner),
                )
        if card not in CHATS:
            continue
        messages = list(thread(card, now))
        inbound = max(at for author, at, *_ in messages if author == "customer")
        human = messages[-1][0] == "user" or card in (17, 22)
        chat = _one(
            conn,
            """INSERT INTO conversations (contact_id, mode, assignee_id, last_inbound_at)
               VALUES (%s, %s, %s, %s) RETURNING id""",
            (contact, "human" if human else "agent", owner if human else None, inbound),
        )
        for author, at, body, cited in messages:
            incoming = author == "customer"
            message = _one(
                conn,
                """INSERT INTO messages (conversation_id, direction, author, user_id, body,
                                         status, sources, created_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (chat, "in" if incoming else "out", author, owner if author == "user" else None,
                 body, "received" if incoming else "delivered", Jsonb([source] if cited else []), at),
            )
        for target, destination, quote in CATALOG["suggestions"]:
            if target != card:
                continue
            if messages[-1][0] != "customer" or quote not in messages[-1][2]:
                raise ValueError("Suggestion does not match the final customer message")
            conn.execute(
                """INSERT INTO proposals (contact_id, deal_id, deal_version, conversation_id,
                       evidence_message_id, evidence_quote, action, before, after, created_at)
                   VALUES (%s, %s, 1, %s, %s, %s, 'move_stage', %s, %s, %s)""",
                (contact, deal, chat, message, quote, Jsonb({"stage_id": stages[stage]}),
                 Jsonb({"stage_id": stages[destination]}), inbound),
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
