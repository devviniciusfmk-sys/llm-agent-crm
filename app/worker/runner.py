"""One step of the worker. The agent call sits outside the write transaction."""
from __future__ import annotations

import logging
from dataclasses import replace

from app.agent.graph import DONT_KNOW, InvalidModelOutput
from app.agent.grounding import passage_before_extra_text, question_heading, supported_text
from app.agent.policy import forbidden_claim, handoff_when_unrecorded
from app.worker.policy import (
    OutboundSpec,
    Plan,
    Settings,
    asks_for_attendant,
    backoff_delay,
    confirm_marked,
    conflict_marked,
    delivery_target,
    invalid_output_language,
    keep_retry_note,
    notice_marked,
    outbound_block,
    plan_from_agent,
    plan_without_agent,
    should_call_agent,
    sources_for,
)
from app.worker.store import (
    LostLock,
    SendError,
    apply_plan,
    claim,
    conversation_id_for,
    fail_message,
    load_chunks,
    load_inbound,
    load_send,
    mark_dead,
    mark_done,
    mark_sent,
    owns,
    release_retry,
    set_mode_human,
    sweep,
)
from contracts.interfaces import AgentUnavailable

log = logging.getLogger("app.worker")


class LocalSender:
    """Accepts the send locally. This build does not call Meta."""

    def __init__(self) -> None:
        self.sent: list[dict] = []

    def send(self, *, to: str | None, recipient: str | None, body: str, message_id: int) -> None:
        if not to and not recipient:
            raise SendError("missing recipient")
        self.sent.append(
            {"to": to, "recipient": recipient, "body": body, "message_id": message_id}
        )


def run_once(conn, *, agent, search, sender, fixed_rule=None, settings: Settings | None = None) -> bool:
    settings = settings or Settings()
    with conn.transaction():
        sweep(conn, settings)
    with conn.transaction():
        job = claim(conn)
    if job is None:
        return False
    try:
        if job["kind"] == "process_inbound":
            _process_inbound(conn, job, agent, search, fixed_rule, settings)
        elif job["kind"] == "send_message":
            _process_send(conn, job, sender, settings)
        else:
            with conn.transaction():
                if owns(conn, job):
                    mark_dead(conn, job, "unknown kind")
    except LostLock:
        log.info("job %s lost its lock", job["id"])
    return True


def _process_inbound(conn, job, agent, search, fixed_rule, settings: Settings) -> None:
    with conn.transaction():
        state = load_inbound(conn, job["message_id"])
    if state is None or state["direction"] != "in":
        _close_without_effect(conn, job, "message missing" if state is None else "not inbound")
        return

    rule = _rule_for(fixed_rule, state["body"])
    conflict = conflict_marked(job.get("last_error"))
    result = None
    invalid_output = False
    if should_call_agent(
        opted_out=state["opted_out"],
        mode=state["mode"],
        rule=rule,
        conflict=conflict,
    ):
        try:
            result = agent.answer(state["history"], state["deal_view"], search)
        except InvalidModelOutput:
            # The fixed notice and the handoff must commit together after the state recheck.
            log.warning("job %s: invalid model output, requesting human handoff", job["id"])
            invalid_output = True
        except AgentUnavailable as exc:
            _retry(conn, job, settings, str(exc), hand_off=True)
            return
        except Exception as exc:
            log.exception("agent failed on job %s", job["id"])
            _retry(conn, job, settings, str(exc), hand_off=False)
            return

    try:
        with conn.transaction():
            if not owns(conn, job):
                raise LostLock()
            conn.execute(
                """
                SELECT ct.id
                FROM messages AS m
                JOIN conversations AS c ON c.id = m.conversation_id
                JOIN contacts AS ct ON ct.id = c.contact_id
                WHERE m.id = %s
                FOR UPDATE OF ct
                """,
                (job["message_id"],),
            )
            fresh = load_inbound(conn, job["message_id"])
            if fresh is None:
                mark_dead(conn, job, "message missing")
                return
            plan = _plan(
                fresh,
                rule,
                result,
                confirm=_should_confirm(job, fresh, rule),
                release=_should_release(job, fresh, rule),
                invalid_output=invalid_output,
                conflict=conflict_marked(job.get("last_error")),
            )
            rows: list[dict] = []
            if plan.outbound is not None:
                chunks = load_chunks(conn, plan.outbound.chunk_ids)
                if result is not None:
                    plan = _check_reply(plan, chunks, fresh["body"], result.language)
                rows = sources_for(plan.outbound.chunk_ids, chunks, settings.quote_limit)
            apply_plan(
                conn,
                job,
                fresh,
                plan,
                rows,
                language=None if result is None else result.language,
            )
    except LostLock:
        raise
    except Exception as exc:
        log.exception("job %s failed while writing", job["id"])
        _retry(conn, job, settings, str(exc), hand_off=False)


def _check_reply(
    plan: Plan, chunks: dict[int, tuple[str, str]], body: str | None, language: str | None
) -> Plan:
    """Recheck the agent's answer against the database before queueing a send."""
    outbound = plan.outbound
    if outbound is None or plan.confirm_opt_out or plan.release_notice or plan.compose_after_save:
        return plan
    ids = outbound.chunk_ids
    notice = handoff_when_unrecorded(body, language)
    if not ids and plan.handoff_after_send and (
        outbound.body == notice or outbound.body in DONT_KNOW.values()
    ):
        return plan
    if ids and all(i in chunks and not question_heading(chunks[i][0]) for i in ids):
        bodies = [chunks[i][1] for i in ids]
        quote = supported_text(outbound.body, bodies)
        if quote and not forbidden_claim(quote):
            return replace(plan, outbound=OutboundSpec(quote, ids))
        passage = passage_before_extra_text(outbound.body, bodies)
        if passage and not forbidden_claim(passage):
            return replace(plan, outbound=OutboundSpec(passage, ids), handoff_after_send=True)
    return replace(plan, outbound=OutboundSpec(notice, ()), handoff_after_send=True)


def _plan(
    state: dict,
    rule: str | None,
    result,
    confirm: bool = False,
    release: bool = False,
    conflict: bool = False,
    invalid_output: bool = False,
) -> Plan:
    notice_lang = None
    if invalid_output:
        rule = "human_handoff"
        release = state["mode"] == "agent" and not state["opted_out"] and not conflict
        if release:
            notice_lang = invalid_output_language(
                state["body"], state["message_id"], state["history"]
            )
    if conflict or result is None:
        return plan_without_agent(
            opted_out=state["opted_out"],
            mode=state["mode"],
            rule=rule,
            body=state["body"],
            confirm=confirm,
            release=release,
            notice_lang=notice_lang,
            conflict=conflict,
        )
    if state["opted_out"] or state["mode"] != "agent":
        return plan_without_agent(
            opted_out=state["opted_out"],
            mode=state["mode"],
            rule=None,
            body=state["body"],
        )
    return plan_from_agent(
        result,
        open_deal=state["open_deal"],
        messages=state["messages"],
        stages=state["stages"],
        conversation_id=state["conversation_id"],
    )


def _process_send(conn, job, sender, settings: Settings) -> None:
    delivered = False
    try:
        with conn.transaction():
            if not owns(conn, job):
                raise LostLock()
            row = load_send(conn, job["message_id"])
            if row is None:
                mark_dead(conn, job, "message missing")
                return
            if row["status"] != "queued":
                mark_done(conn, job, f"not queued: {row['status']}")
                return
            note = job.get("last_error")
            reason = outbound_block(
                confirming=confirm_marked(note),
                releasing=notice_marked(note),
                opted_out_at=row["opted_out_at"],
                mode=row["mode"],
                author=row["author"],
                last_inbound_at=row["last_inbound_at"],
                now=_now(conn),
                window=settings.window,
            )
            if reason is not None:
                fail_message(conn, row["message_id"])
                if _wants_handoff(job):
                    set_mode_human(conn, row["conversation_id"])
                mark_done(conn, job, reason)
                return
            to, recipient = delivery_target(row["phone"], row["wa_user_id"])
            sender.send(to=to, recipient=recipient, body=row["body"], message_id=row["message_id"])
            delivered = True
            mark_sent(conn, row["message_id"])
            if _wants_handoff(job):
                set_mode_human(conn, row["conversation_id"])
            mark_done(conn, job, None)
    except SendError as exc:
        _retry(conn, job, settings, str(exc), hand_off=False, dead_on_last=True)
    except LostLock:
        if delivered:
            _give_up_send(conn, job, "send uncertain")
            return
        raise
    except Exception as exc:
        log.exception("job %s failed while sending", job["id"])
        if delivered:
            _give_up_send(conn, job, "send uncertain")
        else:
            _retry(conn, job, settings, str(exc), hand_off=False, dead_on_last=True)


def _retry(conn, job, settings: Settings, error: str, *, hand_off: bool, dead_on_last: bool = False) -> None:
    with conn.transaction():
        if not owns(conn, job):
            raise LostLock()
        if job["attempts"] >= settings.max_attempts:
            if hand_off:
                conversation_id = conversation_id_for(conn, job["message_id"])
                if conversation_id is not None:
                    set_mode_human(conn, conversation_id)
                mark_done(conn, job, error)
            elif dead_on_last:
                fail_message(conn, job["message_id"])
                if _wants_handoff(job):
                    conversation_id = conversation_id_for(conn, job["message_id"])
                    if conversation_id is not None:
                        set_mode_human(conn, conversation_id)
                mark_dead(conn, job, error)
            else:
                mark_dead(conn, job, error)
            return
        delay = backoff_delay(job["attempts"], settings.backoff_base_seconds)
        release_retry(conn, job, delay, keep_retry_note(job.get("last_error"), error))


def _give_up_send(conn, job, error: str) -> None:
    """The transport may already have accepted the message, so it is not retried."""
    try:
        with conn.transaction():
            if not owns(conn, job):
                raise LostLock()
            fail_message(conn, job["message_id"])
            if _wants_handoff(job):
                conversation_id = conversation_id_for(conn, job["message_id"])
                if conversation_id is not None:
                    set_mode_human(conn, conversation_id)
            mark_dead(conn, job, error)
    except LostLock:
        log.info("job %s lost its lock", job["id"])


def _close_without_effect(conn, job, error: str) -> None:
    try:
        with conn.transaction():
            if owns(conn, job):
                mark_done(conn, job, error)
    except LostLock:
        log.info("job %s lost its lock", job["id"])


def _should_confirm(job: dict, state: dict, rule: str | None) -> bool:
    """The arrival mark covers a chat a person already holds. A fresh agent chat too."""
    if conflict_marked(job.get("last_error")) or rule != "opt_out":
        return False
    if confirm_marked(job.get("last_error")):
        return True
    return not state["opted_out"] and state["mode"] == "agent"


def _should_release(job: dict, state: dict, rule: str | None) -> bool:
    """One notice for the message that asked for a person. A later message has no mark."""
    if conflict_marked(job.get("last_error")):
        return False
    if state["opted_out"] or rule != "human_handoff":
        return False
    if not asks_for_attendant(state["body"]):
        return False
    if notice_marked(job.get("last_error")):
        return True
    return state["mode"] == "agent"


def _rule_for(fixed_rule, body: str):
    if fixed_rule is None:
        return None
    rule = fixed_rule(body)
    if rule in ("opt_out", "human_handoff"):
        return rule
    return None


def _wants_handoff(job: dict) -> bool:
    note = job.get("last_error") or ""
    return note == "after_send=handoff" or note.startswith("after_send=handoff ")


def _now(conn):
    row = conn.execute("SELECT clock_timestamp() AS now").fetchone()
    return row["now"]
