"""Store one delivery in a single transaction. The worker replies later."""
from __future__ import annotations

import os

import psycopg
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row

from app.inbound.parse import Inbound
from app.rules import fixed_rule
from app.worker.policy import arrival_note, defer_human_mode


class MissingDatabase(Exception):
    pass


def store_messages(items: list[Inbound]) -> int:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise MissingDatabase
    with psycopg.connect(url, connect_timeout=3) as conn:
        with conn.transaction():
            with conn.cursor(row_factory=dict_row) as cur:
                return sum(_store_one(conn, cur, item) for item in items)


def _store_one(conn: psycopg.Connection, cur: psycopg.Cursor, item: Inbound) -> int:
    contact_id, conflict, already_out = _contact(conn, cur, item)
    conversation_id, mode = _conversation(cur, contact_id)
    cur.execute(
        """
        INSERT INTO messages (
            conversation_id, provider_message_id, direction, author, body, status
        )
        VALUES (%s, %s, 'in', 'customer', %s, 'received')
        ON CONFLICT (provider_message_id) DO NOTHING
        RETURNING id
        """,
        (conversation_id, item.provider_message_id, item.body),
    )
    inserted = cur.fetchone()
    if inserted is None:
        return 0
    cur.execute(
        "UPDATE conversations SET last_inbound_at = now() WHERE id = %s",
        (conversation_id,),
    )
    rule = fixed_rule(item.body)
    # Two different people sharing one payload are not merged, and neither is unsubscribed.
    fresh_opt_out = rule == "opt_out" and not conflict and not already_out
    if fresh_opt_out:
        cur.execute(
            """
            UPDATE contacts
            SET opted_out_at = COALESCE(opted_out_at, now())
            WHERE id = %s
            """,
            (contact_id,),
        )
    # A later message from someone who left calls a person and stays opted out.
    # The move happens now. The worker still sends the one notice or confirmation.
    call_person = conflict or item.handoff or rule == "human_handoff" or already_out
    if call_person and not defer_human_mode(
        rule=rule,
        conflict=conflict,
        handoff=item.handoff,
        already_out=already_out,
        mode=mode,
        body=item.body,
    ):
        cur.execute(
            "UPDATE conversations SET mode = 'human' WHERE id = %s",
            (conversation_id,),
        )
    cur.execute(
        """
        INSERT INTO jobs (kind, message_id, last_error)
        VALUES ('process_inbound', %s, %s)
        ON CONFLICT (kind, message_id) DO NOTHING
        """,
        (
            inserted["id"],
            arrival_note(
                fresh_opt_out=fresh_opt_out,
                rule=rule,
                body=item.body,
                mode=mode,
                conflict=conflict,
                already_out=already_out,
            ),
        ),
    )
    return 1


def _contact(conn: psycopg.Connection, cur: psycopg.Cursor, item: Inbound) -> tuple[int, bool, bool]:
    error: UniqueViolation | None = None
    for _attempt in range(2):
        try:
            return _contact_once(conn, cur, item)
        except UniqueViolation as exc:
            error = exc
    assert error is not None
    raise error


def _contact_once(
    conn: psycopg.Connection, cur: psycopg.Cursor, item: Inbound
) -> tuple[int, bool, bool]:
    by_phone = _lock(cur, "phone", item.phone)
    by_user = _lock(cur, "wa_user_id", item.wa_user_id)
    if by_phone and by_user and by_phone["id"] != by_user["id"]:
        # Keep both rows. The message stays with the phone so a person can sort it out.
        return by_phone["id"], True, by_phone["opted_out_at"] is not None
    current = by_phone or by_user
    if current is None:
        with conn.transaction():
            cur.execute(
                """
                INSERT INTO contacts (phone, wa_user_id, name)
                VALUES (%s, %s, %s)
                RETURNING id
                """,
                (item.phone, item.wa_user_id, item.name),
            )
            return cur.fetchone()["id"], False, False
    if by_phone and item.wa_user_id and by_phone["wa_user_id"] is None and by_user is None:
        cur.execute(
            """
            UPDATE contacts SET wa_user_id = %s
            WHERE id = %s AND wa_user_id IS NULL
            """,
            (item.wa_user_id, current["id"]),
        )
    if by_user and item.phone and by_user["phone"] is None and by_phone is None:
        cur.execute(
            "UPDATE contacts SET phone = %s WHERE id = %s AND phone IS NULL",
            (item.phone, current["id"]),
        )
    if item.name:
        cur.execute(
            "UPDATE contacts SET name = %s WHERE id = %s AND name = ''",
            (item.name, current["id"]),
        )
    return current["id"], False, current["opted_out_at"] is not None


def _lock(cur: psycopg.Cursor, column: str, value: str | None) -> dict | None:
    if value is None:
        return None
    if column == "phone":
        cur.execute(
            """
            SELECT id, phone, wa_user_id, opted_out_at
            FROM contacts WHERE phone = %s FOR UPDATE
            """,
            (value,),
        )
    elif column == "wa_user_id":
        cur.execute(
            """
            SELECT id, phone, wa_user_id, opted_out_at
            FROM contacts WHERE wa_user_id = %s FOR UPDATE
            """,
            (value,),
        )
    else:
        raise ValueError(column)
    return cur.fetchone()


def _conversation(cur: psycopg.Cursor, contact_id: int) -> tuple[int, str]:
    cur.execute(
        """
        INSERT INTO conversations (contact_id)
        VALUES (%s)
        ON CONFLICT (contact_id) DO NOTHING
        RETURNING id, mode
        """,
        (contact_id,),
    )
    row = cur.fetchone()
    if row is not None:
        return row["id"], row["mode"]
    cur.execute(
        "SELECT id, mode FROM conversations WHERE contact_id = %s FOR UPDATE",
        (contact_id,),
    )
    row = cur.fetchone()
    return row["id"], row["mode"]
