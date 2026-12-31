"""PostgreSQL queue. Effects of one inbound job commit together with the job."""
from __future__ import annotations

from dataclasses import replace

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.agent.grounding import question_heading
from app.agent.policy import confirmation_for_saved, handoff_when_unrecorded
from app.worker.policy import (
    CONFIRM_MARK,
    HANDOFF_MARK,
    NOTICE_MARK,
    DealSnapshot,
    MessageSnap,
    OutboundSpec,
    Plan,
    ProposalSpec,
    Settings,
    StageSnapshot,
    TaskSpec,
    align_proposal,
    deal_title,
    resume_inbound_note,
)
from contracts.interfaces import DealView, Turn

CLAIM_SQL = """
UPDATE jobs AS claimed
SET status = 'running',
    locked_at = clock_timestamp(),
    attempts = claimed.attempts + 1
WHERE claimed.id = (
    SELECT j.id
    FROM jobs AS j
    JOIN messages AS m ON m.id = j.message_id
    WHERE j.status = 'queued'
      AND j.run_after <= clock_timestamp()
      AND NOT EXISTS (
          SELECT 1
          FROM jobs AS other
          JOIN messages AS om ON om.id = other.message_id
          WHERE om.conversation_id = m.conversation_id
            AND other.status = 'running'
      )
      AND NOT EXISTS (
          SELECT 1
          FROM jobs AS earlier
          JOIN messages AS em ON em.id = earlier.message_id
          WHERE em.conversation_id = m.conversation_id
            AND earlier.status IN ('queued', 'running')
            AND (
                em.id < m.id
                OR (em.id = m.id AND earlier.id < j.id)
            )
      )
    ORDER BY m.id, j.id
    FOR UPDATE OF j SKIP LOCKED
    LIMIT 1
)
RETURNING claimed.id, claimed.kind, claimed.message_id, claimed.attempts,
          claimed.locked_at, claimed.last_error
"""


class LostLock(Exception):
    """The sweep took the job back before this attempt committed."""


class SendError(Exception):
    """The transport refused the message before it was accepted."""


def connect(database_url: str):
    return psycopg.connect(database_url, row_factory=dict_row)


def sweep(conn, settings: Settings) -> None:
    """A stuck inbound job returns to the queue. A stuck send becomes dead.

    A recoverable inbound job keeps the once-only mark. A stuck send is not queued again.
    """
    conn.execute(
        """
        WITH stuck AS (
            UPDATE jobs
            SET status = 'done',
                locked_at = NULL,
                last_error = 'lock expired; handed to a person'
            WHERE kind = 'process_inbound'
              AND status = 'running'
              AND locked_at < clock_timestamp() - %s
              AND attempts >= %s
            RETURNING message_id
        )
        UPDATE conversations AS c
        SET mode = 'human'
        FROM messages AS m
        WHERE m.id IN (SELECT message_id FROM stuck)
          AND c.id = m.conversation_id
        """,
        (settings.stuck_after, settings.max_attempts),
    )
    recoverable = conn.execute(
        """
        SELECT id, last_error
        FROM jobs
        WHERE kind = 'process_inbound'
          AND status = 'running'
          AND locked_at < clock_timestamp() - %s
          AND attempts < %s
        FOR UPDATE
        """,
        (settings.stuck_after, settings.max_attempts),
    ).fetchall()
    for row in recoverable:
        conn.execute(
            """
            UPDATE jobs
            SET status = 'queued',
                locked_at = NULL,
                run_after = clock_timestamp(),
                last_error = %s
            WHERE id = %s
              AND status = 'running'
            """,
            (resume_inbound_note(row["last_error"]), row["id"]),
        )
    conn.execute(
        """
        WITH stuck AS (
            UPDATE jobs
            SET status = 'dead',
                locked_at = NULL,
                last_error = 'lock expired; a person decides'
            WHERE kind = 'send_message'
              AND status = 'running'
              AND locked_at < clock_timestamp() - %s
            RETURNING message_id
        )
        UPDATE messages
        SET status = 'failed'
        WHERE id IN (SELECT message_id FROM stuck)
          AND status IN ('queued', 'received')
        """,
        (settings.stuck_after,),
    )


def claim(conn) -> dict | None:
    row = conn.execute(CLAIM_SQL).fetchone()
    return dict(row) if row else None


def owns(conn, job: dict) -> bool:
    row = conn.execute(
        """
        SELECT 1
        FROM jobs
        WHERE id = %s AND status = 'running' AND locked_at = %s
        FOR UPDATE
        """,
        (job["id"], job["locked_at"]),
    ).fetchone()
    return row is not None


def mark_done(conn, job: dict, error: str | None = None) -> None:
    updated = conn.execute(
        """
        UPDATE jobs
        SET status = 'done', locked_at = NULL, last_error = %s
        WHERE id = %s AND status = 'running' AND locked_at = %s
        """,
        (error, job["id"], job["locked_at"]),
    )
    if updated.rowcount != 1:
        raise LostLock()


def mark_dead(conn, job: dict, error: str) -> None:
    updated = conn.execute(
        """
        UPDATE jobs
        SET status = 'dead', locked_at = NULL, last_error = %s
        WHERE id = %s AND status = 'running' AND locked_at = %s
        """,
        (error, job["id"], job["locked_at"]),
    )
    if updated.rowcount != 1:
        raise LostLock()


def release_retry(conn, job: dict, delay, error: str | None) -> None:
    updated = conn.execute(
        """
        UPDATE jobs
        SET status = 'queued',
            locked_at = NULL,
            run_after = clock_timestamp() + %s,
            last_error = %s
        WHERE id = %s AND status = 'running' AND locked_at = %s
        """,
        (delay, error, job["id"], job["locked_at"]),
    )
    if updated.rowcount != 1:
        raise LostLock()


def load_inbound(conn, message_id: int) -> dict | None:
    row = conn.execute(
        """
        SELECT m.id, m.body, m.direction, m.author, m.conversation_id,
               c.contact_id, c.mode, c.last_inbound_at,
               ct.opted_out_at
        FROM messages AS m
        JOIN conversations AS c ON c.id = m.conversation_id
        JOIN contacts AS ct ON ct.id = c.contact_id
        WHERE m.id = %s
        """,
        (message_id,),
    ).fetchone()
    if row is None:
        return None
    messages = _messages(conn, row["conversation_id"])
    stages = _stages(conn)
    deal = _open_deal(conn, row["contact_id"])
    history = [
        Turn(message_id=item.id, author=item.author, body=item.body)
        for item in sorted(messages.values(), key=lambda item: item.id)
    ]
    deal_view = None
    if deal is not None:
        deal_view = DealView(
            id=deal.id,
            version=deal.version,
            stage_key=deal.stage_key,
            value_cents=deal.value_cents,
        )
    return {
        "message_id": row["id"],
        "body": row["body"],
        "direction": row["direction"],
        "author": row["author"],
        "conversation_id": row["conversation_id"],
        "contact_id": row["contact_id"],
        "mode": row["mode"],
        "last_inbound_at": row["last_inbound_at"],
        "opted_out": row["opted_out_at"] is not None,
        "messages": messages,
        "stages": stages,
        "open_deal": deal,
        "history": history,
        "deal_view": deal_view,
    }


def load_chunks(conn, chunk_ids: tuple[int, ...] | list[int]) -> dict[int, tuple[str, str]]:
    if not chunk_ids:
        return {}
    rows = conn.execute(
        """
        SELECT c.id, d.title, c.heading, c.body
        FROM kb_chunks AS c
        JOIN kb_documents AS d ON d.id = c.document_id
        WHERE d.active AND c.id = ANY(%s)
        """,
        (list(chunk_ids),),
    ).fetchall()
    # Sending the body alone would strip a question in the section heading.
    return {
        row["id"]: (row["title"], row["body"])
        for row in rows if not question_heading(row.get("heading", ""))
    }


def load_send(conn, message_id: int) -> dict | None:
    return conn.execute(
        """
        SELECT m.id AS message_id, m.body, m.author, m.status, m.conversation_id,
               c.mode, c.last_inbound_at,
               ct.opted_out_at, ct.phone, ct.wa_user_id
        FROM messages AS m
        JOIN conversations AS c ON c.id = m.conversation_id
        JOIN contacts AS ct ON ct.id = c.contact_id
        WHERE m.id = %s
        FOR UPDATE OF m
        """,
        (message_id,),
    ).fetchone()


def fail_message(conn, message_id: int) -> None:
    conn.execute(
        """
        UPDATE messages
        SET status = 'failed'
        WHERE id = %s AND status NOT IN ('sent', 'delivered', 'read')
        """,
        (message_id,),
    )


def mark_sent(conn, message_id: int) -> None:
    conn.execute(
        """
        UPDATE messages
        SET status = 'sent'
        WHERE id = %s AND status = 'queued'
        """,
        (message_id,),
    )


def set_mode_human(conn, conversation_id: int) -> None:
    conn.execute(
        "UPDATE conversations SET mode = 'human' WHERE id = %s AND mode <> 'human'",
        (conversation_id,),
    )


def set_opted_out(conn, contact_id: int) -> None:
    conn.execute(
        """
        UPDATE contacts
        SET opted_out_at = clock_timestamp()
        WHERE id = %s AND opted_out_at IS NULL
        """,
        (contact_id,),
    )


def apply_plan(
    conn,
    job: dict,
    state: dict,
    plan: Plan,
    sources: list[dict],
    *,
    language: str | None = None,
) -> None:
    """Write every effect, then close the job. A lost lock rolls the write back."""
    if not owns(conn, job):
        raise LostLock()
    if plan.set_opted_out:
        set_opted_out(conn, state["contact_id"])
    if plan.mode_human:
        set_mode_human(conn, state["conversation_id"])

    resolved = _resolve_deal(conn, state, plan)
    saved = 0
    saved_follow_up = False
    if resolved is not None:
        deal_id, deal_version, stage_id, value_cents = resolved
        for proposal in plan.proposals:
            aligned = align_proposal(proposal, stage_id=stage_id, value_cents=value_cents)
            if aligned is None:
                continue
            _replace_proposal(conn, state, deal_id, deal_version, aligned)
            saved += 1
        if plan.task is not None:
            _insert_task(conn, deal_id, plan.task)
            saved_follow_up = True
    sending = plan
    cited = sources
    if plan.compose_after_save:
        body, person = confirmation_for_saved(
            saved_proposals=saved,
            saved_follow_up=saved_follow_up,
            asked_proposals=plan.asked_proposals,
            asked_follow_up=plan.asked_follow_up,
            language=language,
            customer_text=state["body"],
        )
        sending = replace(
            plan,
            outbound=OutboundSpec(body=body, chunk_ids=()),
            handoff_after_send=person or plan.handoff_after_send,
            mode_human=False,
        )
        cited = []
    # Planned changes that the write dropped are the same as a change never stored.
    elif saved == 0 and plan.proposals and plan.outbound is not None:
        sending = replace(
            plan,
            outbound=OutboundSpec(
                body=handoff_when_unrecorded(state["body"], language),
                chunk_ids=(),
            ),
            handoff_after_send=True,
        )
        cited = []
    if sending.outbound is not None:
        _enqueue_reply(conn, state["conversation_id"], sending, cited)
    mark_done(conn, job, None)


def conversation_id_for(conn, message_id: int) -> int | None:
    row = conn.execute(
        "SELECT conversation_id FROM messages WHERE id = %s",
        (message_id,),
    ).fetchone()
    return None if row is None else row["conversation_id"]


def _messages(conn, conversation_id: int) -> dict[int, MessageSnap]:
    rows = conn.execute(
        """
        SELECT id, conversation_id, direction, author, body
        FROM messages
        WHERE conversation_id = %s
        ORDER BY id
        """,
        (conversation_id,),
    ).fetchall()
    return {
        row["id"]: MessageSnap(
            id=row["id"],
            conversation_id=row["conversation_id"],
            direction=row["direction"],
            author=row["author"],
            body=row["body"],
        )
        for row in rows
    }


def _stages(conn) -> dict[str, StageSnapshot]:
    rows = conn.execute("SELECT id, key, kind FROM stages").fetchall()
    return {
        row["key"]: StageSnapshot(id=row["id"], key=row["key"], kind=row["kind"])
        for row in rows
    }


def _open_deal(conn, contact_id: int) -> DealSnapshot | None:
    row = conn.execute(
        """
        SELECT d.id, d.version, d.stage_id, d.value_cents, d.created_at,
               d.archived_at, s.key AS stage_key, s.kind AS stage_kind
        FROM deals AS d
        JOIN stages AS s ON s.id = d.stage_id
        WHERE d.contact_id = %s
          AND d.archived_at IS NULL
          AND s.kind = 'open'
        ORDER BY d.created_at DESC, d.id DESC
        LIMIT 1
        """,
        (contact_id,),
    ).fetchone()
    if row is None:
        return None
    return DealSnapshot(
        id=row["id"],
        version=row["version"],
        stage_id=row["stage_id"],
        stage_key=row["stage_key"],
        stage_kind=row["stage_kind"],
        value_cents=row["value_cents"],
        created_at=row["created_at"],
        archived=row["archived_at"] is not None,
    )


def _resolve_deal(conn, state: dict, plan: Plan) -> tuple[int, int, int, int] | None:
    """Create the deal only when the fresh read still shows no open deal.

    The tuple is id, version, stage_id and value_cents from that same read.
    """
    fresh = _open_deal(conn, state["contact_id"])
    if fresh is not None:
        return fresh.id, fresh.version, fresh.stage_id, fresh.value_cents
    if not plan.create_deal:
        return None
    stage = conn.execute("SELECT id FROM stages WHERE key = 'new' FOR UPDATE").fetchone()
    if stage is None:
        raise RuntimeError("stage new is missing")
    title = deal_title(state["body"])
    created = conn.execute(
        """
        INSERT INTO deals (contact_id, title, value_cents, stage_id, position)
        SELECT %s, %s, 0, s.id, COALESCE(MAX(d.position), 0) + 1
        FROM stages AS s
        LEFT JOIN deals AS d ON d.stage_id = s.id AND d.archived_at IS NULL
        WHERE s.key = 'new'
        GROUP BY s.id
        RETURNING id, version, stage_id
        """,
        (state["contact_id"], title),
    ).fetchone()
    conn.execute(
        """
        INSERT INTO deal_events (deal_id, actor, action, before, after)
        VALUES (%s, 'agent', 'created', NULL, %s)
        """,
        (
            created["id"],
            Jsonb({"stage_id": created["stage_id"], "title": title, "value_cents": 0}),
        ),
    )
    return created["id"], created["version"], created["stage_id"], 0


def _replace_proposal(conn, state: dict, deal_id: int, deal_version: int, proposal: ProposalSpec) -> None:
    """Expire the old pending row, then insert. Same transaction, two statements.

    One statement is not enough: PostgreSQL may check the unique pending index
    before it sees the expire.
    """
    conn.execute(
        """
        UPDATE proposals
        SET status = 'expired', decided_at = clock_timestamp()
        WHERE deal_id = %s AND action = %s AND status = 'pending'
        """,
        (deal_id, proposal.action),
    )
    conn.execute(
        """
        INSERT INTO proposals (
            contact_id, deal_id, deal_version, conversation_id,
            evidence_message_id, evidence_quote, action, before, after
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            state["contact_id"],
            deal_id,
            deal_version,
            state["conversation_id"],
            proposal.evidence_message_id,
            proposal.evidence_quote,
            proposal.action,
            Jsonb(proposal.before),
            Jsonb(proposal.after),
        ),
    )


def _insert_task(conn, deal_id: int, task: TaskSpec) -> None:
    conn.execute(
        """
        INSERT INTO tasks (deal_id, title, due_at, created_by)
        VALUES (%s, %s, clock_timestamp() + make_interval(hours => %s), 'agent')
        """,
        (deal_id, task.title, task.in_hours),
    )


def _enqueue_reply(conn, conversation_id: int, plan: Plan, sources: list[dict]) -> None:
    assert plan.outbound is not None
    if plan.handoff_after_send:
        note = HANDOFF_MARK
    elif plan.confirm_opt_out:
        note = CONFIRM_MARK
    elif plan.release_notice:
        note = NOTICE_MARK
    else:
        note = None
    created = conn.execute(
        """
        INSERT INTO messages (conversation_id, direction, author, body, status, sources)
        VALUES (%s, 'out', 'agent', %s, 'queued', %s)
        RETURNING id
        """,
        (conversation_id, plan.outbound.body, Jsonb(sources)),
    ).fetchone()
    conn.execute(
        """
        INSERT INTO jobs (kind, message_id, status, last_error)
        VALUES ('send_message', %s, 'queued', %s)
        """,
        (created["id"], note),
    )


