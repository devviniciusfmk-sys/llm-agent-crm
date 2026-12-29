from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterable
from typing import Any

try:
    import psycopg
except ImportError:  # pragma: no cover - optional in offline test env without psycopg
    psycopg = None  # type: ignore[assignment]



def get_connection() -> Any:
    """Open a psycopg 3 connection using DATABASE_URL."""
    if psycopg is None:
        raise RuntimeError("psycopg 3 is required to connect to PostgreSQL")
    dsn = os.environ["DATABASE_URL"]
    return psycopg.connect(dsn)


def _with_connection(conn: Any | None, fn: Callable[[Any], Any]) -> Any:
    if conn is not None:
        return fn(conn)
    with get_connection() as managed_conn:
        return fn(managed_conn)


def enqueue(messages: Iterable[dict[str, Any]], *, conn: Any | None = None) -> int:
    """Persist inbound webhook messages and enqueue one job per new message in one transaction."""
    items = list(messages)
    if not items:
        return 0

    def _run(db: Any) -> int:
        enqueued = 0
        with db.transaction():
            with db.cursor() as cur:
                for item in items:
                    provider_id = item["provider_id"]
                    phone = item["phone"]
                    name = item["name"]
                    text = item["text"]

                    cur.execute(
                        """
                        INSERT INTO contacts (name, phone)
                        VALUES (%s, %s)
                        ON CONFLICT (phone) DO UPDATE
                            SET name = EXCLUDED.name,
                                updated_at = now()
                        RETURNING id
                        """,
                        (name, phone),
                    )
                    contact_id = cur.fetchone()[0]

                    cur.execute(
                        """
                        INSERT INTO conversations (contact_id, last_inbound_at)
                        VALUES (%s, now())
                        ON CONFLICT (contact_id) DO UPDATE
                            SET last_inbound_at = now(),
                                updated_at = now()
                        RETURNING id
                        """,
                        (contact_id,),
                    )
                    conversation_id = cur.fetchone()[0]

                    cur.execute(
                        """
                        INSERT INTO messages (
                            conversation_id,
                            provider_message_id,
                            direction,
                            sender_type,
                            body,
                            delivery_status
                        )
                        VALUES (%s, %s, 'inbound', 'contact', %s, 'delivered')
                        ON CONFLICT (provider_message_id)
                            WHERE provider_message_id IS NOT NULL
                        DO NOTHING
                        RETURNING id
                        """,
                        (conversation_id, provider_id, text),
                    )
                    row = cur.fetchone()
                    if row is None:
                        continue

                    message_id = row[0]
                    cur.execute(
                        """
                        INSERT INTO jobs (job_type, message_id, payload)
                        VALUES ('inbound_message', %s, %s::jsonb)
                        ON CONFLICT (message_id)
                            WHERE message_id IS NOT NULL
                        DO NOTHING
                        """,
                        (message_id, json.dumps({"provider_id": provider_id})),
                    )
                    enqueued += 1
        return enqueued

    return _with_connection(conn, _run)


def run_once(
    *,
    conn: Any | None = None,
    decide_fn: Callable[..., dict[str, Any]] | None = None,
) -> bool:
    """Claim and process at most one ready job respecting per-contact FIFO order."""

    def _run(db: Any) -> bool:
        with db.transaction():
            with db.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                        j.id,
                        j.message_id,
                        m.conversation_id,
                        m.body,
                        c.id AS contact_id,
                        c.name,
                        (c.opted_out_at IS NOT NULL) AS opted_out,
                        conv.mode
                    FROM jobs j
                    JOIN messages m ON m.id = j.message_id
                    JOIN conversations conv ON conv.id = m.conversation_id
                    JOIN contacts c ON c.id = conv.contact_id
                    WHERE j.status = 'pending'
                      AND j.next_run_at <= now()
                      AND NOT EXISTS (
                          SELECT 1
                          FROM jobs j2
                          JOIN messages m2 ON m2.id = j2.message_id
                          JOIN conversations conv2 ON conv2.id = m2.conversation_id
                          WHERE conv2.contact_id = c.id
                            AND j2.status IN ('pending', 'processing')
                            AND j2.id < j.id
                      )
                    ORDER BY j.id ASC
                    FOR UPDATE OF j SKIP LOCKED
                    LIMIT 1
                    """
                )
                row = cur.fetchone()
                if row is None:
                    return False

                (
                    job_id,
                    message_id,
                    conversation_id,
                    body,
                    contact_id,
                    name,
                    opted_out,
                    mode,
                ) = row

                cur.execute(
                    """
                    UPDATE jobs
                    SET status = 'processing',
                        locked_at = now(),
                        updated_at = now()
                    WHERE id = %s
                    """,
                    (job_id,),
                )

                try:
                    turn_fn = decide_fn
                    if turn_fn is None:
                        from app.graph import decide_turn

                        turn_fn = decide_turn
                    with db.transaction():
                        decision = turn_fn(
                            message=body,
                            name=name,
                            opted_out=bool(opted_out),
                            mode=mode,
                        )
                        intent = decision.get("intent")
                        reply = decision.get("reply")
                        escalate = bool(decision.get("escalate", False))

                        if intent == "opt_out":
                            cur.execute(
                                """
                                UPDATE contacts
                                SET opted_out_at = COALESCE(opted_out_at, now()),
                                    updated_at = now()
                                WHERE id = %s
                                """,
                                (contact_id,),
                            )

                        if escalate:
                            cur.execute(
                                """
                                UPDATE conversations
                                SET mode = 'human',
                                    updated_at = now()
                                WHERE id = %s
                                """,
                                (conversation_id,),
                            )

                        if reply is not None and str(reply).strip():
                            cur.execute(
                                """
                                INSERT INTO messages (
                                    conversation_id,
                                    reply_to_id,
                                    direction,
                                    sender_type,
                                    body,
                                    delivery_status
                                )
                                VALUES (%s, %s, 'outbound', 'agent', %s, 'pending')
                                ON CONFLICT (reply_to_id)
                                    WHERE direction = 'outbound' AND reply_to_id IS NOT NULL
                                DO NOTHING
                                """,
                                (conversation_id, message_id, str(reply)),
                            )

                    cur.execute(
                        """
                        UPDATE jobs
                        SET status = 'done',
                            locked_at = NULL,
                            updated_at = now()
                        WHERE id = %s
                        """,
                        (job_id,),
                    )
                except Exception as exc:
                    cur.execute(
                        """
                        UPDATE jobs
                        SET attempts = attempts + 1,
                            status = CASE
                                WHEN attempts + 1 >= max_attempts THEN 'failed'
                                ELSE 'pending'
                            END,
                            next_run_at = now() + (INTERVAL '15 seconds' * (attempts + 1)),
                            locked_at = NULL,
                            last_error = %s,
                            updated_at = now()
                        WHERE id = %s
                        """,
                        (str(exc), job_id),
                    )
                return True

    return _with_connection(conn, _run)
