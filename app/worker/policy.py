"""Decisions for the queue, the 24 hour window and the worker effects.

The database applies these results. Nothing here opens a connection.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Literal

from app.agent.policy import customer_language, handoff_when_unrecorded, notice_language
from app.rules import HUMAN_REQUEST, MEDIA_BODY
from contracts.interfaces import AgentResult, Turn

HANDOFF_MARK = "after_send=handoff"
CONFIRM_MARK = "opt_out_confirm"
NOTICE_MARK = "attendant_notice"
CONFLICT_MARK = "identity_conflict"
QUOTE_LIMIT = 200


@dataclass(frozen=True)
class Settings:
    stuck_after: timedelta = timedelta(minutes=2)
    max_attempts: int = 3
    backoff_base_seconds: int = 5
    window: timedelta = timedelta(hours=24)
    quote_limit: int = QUOTE_LIMIT


@dataclass(frozen=True)
class DealSnapshot:
    id: int
    version: int
    stage_id: int
    stage_key: str
    stage_kind: str
    value_cents: int
    created_at: datetime
    archived: bool = False


@dataclass(frozen=True)
class StageSnapshot:
    id: int
    key: str
    kind: str


@dataclass(frozen=True)
class MessageSnap:
    id: int
    conversation_id: int
    direction: str
    author: str
    body: str


@dataclass(frozen=True)
class JobView:
    id: int
    kind: str
    message_id: int
    status: str
    run_after: datetime
    attempts: int = 0


@dataclass(frozen=True)
class MsgView:
    id: int
    conversation_id: int


@dataclass(frozen=True)
class ProposalSpec:
    action: str
    before: dict
    after: dict
    evidence_message_id: int
    evidence_quote: str


@dataclass(frozen=True)
class OutboundSpec:
    body: str
    chunk_ids: tuple[int, ...]


@dataclass(frozen=True)
class TaskSpec:
    title: str
    in_hours: int


@dataclass(frozen=True)
class Plan:
    set_opted_out: bool = False
    mode_human: bool = False
    handoff_after_send: bool = False
    confirm_opt_out: bool = False
    release_notice: bool = False
    create_deal: bool = False
    deal_id: int | None = None
    proposals: tuple[ProposalSpec, ...] = ()
    task: TaskSpec | None = None
    outbound: OutboundSpec | None = None
    # When a write was asked, the store writes the sentence after the save.
    compose_after_save: bool = False
    asked_proposals: int = 0
    asked_follow_up: bool = False


def window_open(last_inbound_at: datetime | None, now: datetime, window: timedelta | None = None) -> bool:
    """True while the last customer message is strictly inside the window."""
    if last_inbound_at is None:
        return False
    span = window if window is not None else timedelta(hours=24)
    return now - last_inbound_at < span


def block_reason(
    *,
    opted_out_at: datetime | None,
    mode: str,
    author: str,
    last_inbound_at: datetime | None,
    now: datetime,
    window: timedelta | None = None,
) -> str | None:
    """Why a queued outbound must not leave, checked again at send time."""
    if opted_out_at is not None:
        return "opted_out"
    if not window_open(last_inbound_at, now, window):
        return "window_closed"
    if author == "agent" and mode != "agent":
        return "wrong_mode"
    if author == "user" and mode != "human":
        return "wrong_mode"
    if author not in ("agent", "user"):
        return "wrong_mode"
    return None


def delivery_target(phone: str | None, wa_user_id: str | None) -> tuple[str | None, str | None]:
    """Phone uses `to`. Without a phone, the username uses `recipient`."""
    if phone:
        return phone, None
    return None, wa_user_id


def quote_prefix(body: str, limit: int = QUOTE_LIMIT) -> str:
    """The stored quote is the start of the chunk body."""
    return body[:limit]


def sources_for(
    chunk_ids: tuple[int, ...] | list[int],
    chunks: dict[int, tuple[str, str]],
    limit: int = QUOTE_LIMIT,
) -> list[dict]:
    """Keep ids that exist in the database, in the agent's order."""
    sources: list[dict] = []
    seen: set[int] = set()
    for chunk_id in chunk_ids:
        if chunk_id in seen:
            continue
        seen.add(chunk_id)
        found = chunks.get(chunk_id)
        if found is None:
            continue
        title, body = found
        sources.append(
            {
                "chunk_id": chunk_id,
                "document_title": title,
                "quote": quote_prefix(body, limit),
            }
        )
    return sources


def deal_title(body: str) -> str:
    line = ""
    for part in body.splitlines():
        if part.strip():
            line = part.strip()
            break
    line = line[:80].strip()
    return line or "New deal"


def select_open_deal(deals: list[DealSnapshot]) -> DealSnapshot | None:
    """The newest open deal. Won, lost and archived deals do not count."""
    open_deals = [deal for deal in deals if not deal.archived and deal.stage_kind == "open"]
    if not open_deals:
        return None
    return max(open_deals, key=lambda deal: (deal.created_at, deal.id))


def lock_expired(locked_at: datetime | None, now: datetime, stuck_after: timedelta) -> bool:
    if locked_at is None:
        return False
    return now - locked_at > stuck_after


def sweep_outcome(kind: str, attempts: int, max_attempts: int) -> str:
    """process_inbound returns to the queue. send_message never does."""
    if kind == "send_message":
        return "dead"
    if kind == "process_inbound" and attempts >= max_attempts:
        return "handoff"
    if kind == "process_inbound":
        return "requeue"
    return "dead"


def backoff_delay(attempts: int, base_seconds: int) -> timedelta:
    step = max(attempts - 1, 0)
    return timedelta(seconds=base_seconds * (2**step))


def handoff_marked(last_error: str | None) -> bool:
    return bool(last_error) and (
        last_error == HANDOFF_MARK or last_error.startswith(HANDOFF_MARK + " ")
    )


def keep_handoff_mark(last_error: str | None, error: str | None) -> str | None:
    if handoff_marked(last_error):
        if error:
            return f"{HANDOFF_MARK} {error}"
        return HANDOFF_MARK
    return error


def confirm_marked(last_error: str | None) -> bool:
    return bool(last_error) and (
        last_error == CONFIRM_MARK or last_error.startswith(CONFIRM_MARK + " ")
    )


def notice_marked(last_error: str | None) -> bool:
    return bool(last_error) and (
        last_error == NOTICE_MARK or last_error.startswith(NOTICE_MARK + " ")
    )


def conflict_marked(last_error: str | None) -> bool:
    return bool(last_error) and (
        last_error == CONFLICT_MARK or last_error.startswith(CONFLICT_MARK + " ")
    )


def keep_retry_note(last_error: str | None, error: str | None) -> str | None:
    """A retry keeps the handoff mark, the opt-out confirmation or the attendant notice."""
    if conflict_marked(last_error):
        if error:
            return f"{CONFLICT_MARK} {error}"
        return CONFLICT_MARK
    if handoff_marked(last_error):
        return keep_handoff_mark(last_error, error)
    if confirm_marked(last_error):
        if error:
            return f"{CONFIRM_MARK} {error}"
        return CONFIRM_MARK
    if notice_marked(last_error):
        if error:
            return f"{NOTICE_MARK} {error}"
        return NOTICE_MARK
    return error


LOCK_EXPIRED_NOTE = "lock expired"


def resume_inbound_note(last_error: str | None) -> str:
    """A recoverable inbound job keeps its once-only mark after the lock dies."""
    note = keep_retry_note(last_error, LOCK_EXPIRED_NOTE)
    if note is None:
        return LOCK_EXPIRED_NOTE
    return note


def expired_send_leaves_human(last_error: str | None) -> bool:
    """A failed confirmation does not move the chat. The notice already did."""
    return handoff_marked(last_error)


def outbound_block(
    *,
    confirming: bool,
    releasing: bool = False,
    opted_out_at: datetime | None,
    mode: str,
    author: str,
    last_inbound_at: datetime | None,
    now: datetime,
    window: timedelta | None = None,
) -> str | None:
    """The opt-out confirmation may leave after the contact is already out.

    It may also leave when a person already holds the chat. The one attendant
    notice may leave after that move. Every other automatic message stays
    blocked. A closed window still blocks both.
    """
    reason = block_reason(
        opted_out_at=opted_out_at,
        mode=mode,
        author=author,
        last_inbound_at=last_inbound_at,
        now=now,
        window=window,
    )
    if confirming and reason in ("opted_out", "wrong_mode"):
        if not window_open(last_inbound_at, now, window):
            return "window_closed"
        return None
    if releasing and reason == "wrong_mode":
        if not window_open(last_inbound_at, now, window):
            return "window_closed"
        return None
    return reason


# One short confirmation. No price, no product, no second sentence of sales.
_CONFIRM = {
    "pt": "Certo. Você não vai receber mais mensagens.",
    "es": "Listo. No va a recibir más mensajes.",
    "en": "All set. You will not get more messages.",
}
# Fixed notice. A person will take the chat. No deadline.
_ATTENDANT = {
    "pt": "Uma pessoa da equipe vai atender.",
    "es": "Una persona del equipo va a atender.",
    "en": "Someone from the team will take care of this.",
}
_WORD = re.compile(r"[^\W\d_]+")
_EN_COMMAND = frozenset({"stop", "unsubscribe"})
_ES_COMMAND = frozenset({"baja", "salir"})
_PT_HINT = frozenset(
    {"nao", "não", "quero", "parar", "pare", "mensagem", "mensagens", "lista"}
)


def client_language(body: str | None) -> Literal["pt", "es", "en"]:
    """Language of this message. It does not decide opt-out or handoff.

    A one-word English or Spanish command is enough. The shared word list misses
    those commands, so they are named here. Everything else uses the reader that
    already ships on this base.
    """
    raw = body or ""
    if "¿" in raw or "¡" in raw:
        return "es"
    words = set(_WORD.findall(raw.casefold()))
    if words & _ES_COMMAND:
        return "es"
    if words & _EN_COMMAND and not (words & _PT_HINT):
        return "en"
    return customer_language(raw)


def opt_out_confirmation(body: str) -> str:
    """The single confirmation for a command the rule already accepted."""
    return _CONFIRM[client_language(body)]


def attendant_notice(body: str | None) -> str:
    """Fixed notice that a person will take the chat. No deadline and no offer."""
    return _ATTENDANT[client_language(body)]


def invalid_output_language(body: str | None, message_id: int, history: Sequence[Turn]) -> str:
    """Prefer this turn. Ignore staff, model replies and later queued messages."""
    language = notice_language(body)
    if not language:
        for turn in reversed(history):
            if turn.author == "customer" and turn.message_id < message_id:
                language = notice_language(turn.body)
                if language:
                    break
    return language or customer_language(body)


def asks_for_attendant(body: str | None) -> bool:
    """True when the existing attendant phrase matches. Media and an exit doubt do not."""
    if not body or body.strip().casefold() in MEDIA_BODY:
        return False
    return HUMAN_REQUEST.search(body) is not None


def defer_human_mode(
    *,
    rule: str | None,
    conflict: bool,
    handoff: bool,
    already_out: bool,
    mode: str,
    body: str | None,
) -> bool:
    """The chat moves to a person on arrival, including an attendant request.

    The one notice is allowed through wrong_mode afterwards. Media, an exit
    doubt, a conflict and someone already out also move on arrival and get no
    new sentence, so a later message cannot be answered by the agent.
    """
    del rule, conflict, handoff, already_out, mode, body
    return False


def arrival_note(
    *,
    fresh_opt_out: bool,
    rule: str | None,
    body: str | None,
    mode: str,
    conflict: bool,
    already_out: bool,
) -> str | None:
    """Mark the inbound job once. A repeat has no mark and stays silent."""
    if conflict:
        return CONFLICT_MARK
    if fresh_opt_out:
        return CONFIRM_MARK
    if (
        rule == "human_handoff"
        and mode == "agent"
        and not conflict
        and not already_out
        and asks_for_attendant(body)
    ):
        return NOTICE_MARK
    return None


def should_call_agent(
    *,
    opted_out: bool,
    mode: str,
    rule: str | None,
    conflict: bool = False,
) -> bool:
    if conflict or opted_out or mode != "agent":
        return False
    if rule in ("opt_out", "human_handoff"):
        return False
    return True


def _known_rule(rule: str | None) -> str | None:
    if rule in ("opt_out", "human_handoff"):
        return rule
    return None


def plan_without_agent(
    *,
    opted_out: bool,
    mode: str,
    rule: str | None,
    body: str | None = None,
    confirm: bool = False,
    release: bool = False,
    conflict: bool = False,
    notice_lang: str | None = None,
) -> Plan:
    """A clear opt-out confirms once. An attendant request notifies once.

    confirm is true only for the message that unsubscribed. A later command,
    and anyone already out, gets no text. A conflict recorded at arrival
    stays in force after the chat returns to the agent: nobody is
    unsubscribed and nothing is sent. release is true only for the message
    that moved the chat to a person on request or after an invalid model
    answer. Media and an exit doubt stay silent.
    """
    rule = _known_rule(rule)
    if conflict:
        return Plan(mode_human=True)
    if release and rule == "human_handoff" and not opted_out:
        return Plan(
            mode_human=True,
            release_notice=True,
            outbound=OutboundSpec(
                body=_ATTENDANT[notice_lang] if notice_lang else attendant_notice(body),
                chunk_ids=(),
            ),
        )
    if opted_out and not confirm:
        return Plan(mode_human=True)
    if rule == "opt_out":
        if not confirm:
            if mode == "human":
                return Plan(mode_human=True)
            return Plan(set_opted_out=not opted_out)
        return Plan(
            set_opted_out=not opted_out,
            confirm_opt_out=True,
            outbound=OutboundSpec(body=opt_out_confirmation(body or ""), chunk_ids=()),
        )
    if rule == "human_handoff" or mode == "human":
        return Plan(mode_human=True)
    return Plan()


def build_task(title: str | None, hours: int | None) -> TaskSpec | None:
    if title is None or not title.strip():
        return None
    if hours is None or hours < 0:
        return None
    return TaskSpec(title=title.strip(), in_hours=hours)


def build_proposal(
    change,
    *,
    messages: dict[int, MessageSnap],
    stages: dict[str, StageSnapshot],
    conversation_id: int,
    current_stage_id: int,
    current_value: int,
) -> ProposalSpec | None:
    """Drop a change whose proof is not a customer sentence in this conversation."""
    action = getattr(change, "action", None)
    if action not in ("move_stage", "set_value"):
        return None
    quote = getattr(change, "evidence_quote", "") or ""
    if not quote.strip():
        return None
    message = messages.get(change.evidence_message_id)
    if message is None or message.conversation_id != conversation_id or message.direction != "in":
        return None
    if quote not in message.body:
        return None
    if action == "move_stage":
        stage = stages.get(change.stage_key or "")
        if stage is None or stage.kind != "open":
            return None
        before = {"stage_id": current_stage_id}
        after = {"stage_id": stage.id}
    else:
        if change.value_cents is None or change.value_cents < 0:
            return None
        before = {"value_cents": current_value}
        after = {"value_cents": change.value_cents}
    return ProposalSpec(
        action=action,
        before=before,
        after=after,
        evidence_message_id=change.evidence_message_id,
        evidence_quote=quote,
    )


def align_proposal(proposal: ProposalSpec, *, stage_id: int, value_cents: int) -> ProposalSpec | None:
    """Rewrite before from the deal read in this write. Drop a change that is already true."""
    if proposal.action == "move_stage":
        before = {"stage_id": stage_id}
    elif proposal.action == "set_value":
        before = {"value_cents": value_cents}
    else:
        return None
    if before == proposal.after:
        return None
    return replace(proposal, before=before)


def _customer_body(messages: dict[int, MessageSnap], conversation_id: int) -> str | None:
    latest: MessageSnap | None = None
    for message in messages.values():
        if message.conversation_id != conversation_id or message.direction != "in":
            continue
        if latest is None or message.id > latest.id:
            latest = message
    return None if latest is None else latest.body


def plan_from_agent(
    result: AgentResult,
    *,
    open_deal: DealSnapshot | None,
    messages: dict[int, MessageSnap],
    stages: dict[str, StageSnapshot],
    conversation_id: int,
) -> Plan:
    """Rules 1, 5 and 8 start here: which deal, which proposals, which sources."""
    if result.intent == "opt_out":
        return Plan(set_opted_out=True)

    create_deal = result.intent == "sales_interest" and open_deal is None
    current_stage_id: int | None
    current_value: int
    if create_deal:
        new_stage = stages.get("new")
        current_stage_id = new_stage.id if new_stage is not None else None
        current_value = 0
    elif open_deal is not None:
        current_stage_id = open_deal.stage_id
        current_value = open_deal.value_cents
    else:
        current_stage_id = None
        current_value = 0

    has_deal = create_deal or open_deal is not None
    proposals: list[ProposalSpec] = []
    if has_deal and current_stage_id is not None:
        for change in result.changes:
            spec = build_proposal(
                change,
                messages=messages,
                stages=stages,
                conversation_id=conversation_id,
                current_stage_id=current_stage_id,
                current_value=current_value,
            )
            if spec is not None:
                proposals.append(spec)

    asked_task = build_task(result.follow_up_title, result.follow_up_in_hours)
    asked_follow_up = asked_task is not None
    task = asked_task if has_deal else None
    asked_proposals = len(result.changes) + max(result.unstored, 0)
    # A write the model names, with no draft, still counts. "none" does not. None is not "none":
    # the model did not say, so its text is not sent and a person is called.
    if result.customer_request == "change" and asked_proposals == 0:
        asked_proposals = 1
    elif result.customer_request == "follow_up" and not asked_follow_up:
        asked_follow_up = True
    handoff = bool(result.handoff or result.intent == "human_handoff")
    uninformed = result.customer_request is None
    # A requested write is confirmed only after the save, from what was stored.
    if asked_proposals > 0 or asked_follow_up or uninformed:
        return Plan(
            create_deal=create_deal,
            deal_id=None if open_deal is None else open_deal.id,
            proposals=tuple(proposals),
            task=task,
            outbound=None,
            mode_human=False,
            handoff_after_send=handoff or uninformed,
            compose_after_save=True,
            asked_proposals=asked_proposals,
            asked_follow_up=asked_follow_up,
        )

    outbound = None
    if result.reply is not None and result.reply.strip():
        outbound = OutboundSpec(body=result.reply, chunk_ids=tuple(result.source_chunk_ids))

    # The model asked for a change this plan will not store. The reply is not sent.
    if result.changes and not proposals:
        outbound = OutboundSpec(
            body=handoff_when_unrecorded(
                _customer_body(messages, conversation_id),
                result.language,
            ),
            chunk_ids=(),
        )
        handoff = True
    return Plan(
        create_deal=create_deal,
        deal_id=None if open_deal is None else open_deal.id,
        proposals=tuple(proposals),
        task=task,
        outbound=None if handoff and outbound is None else outbound,
        mode_human=handoff and outbound is None,
        handoff_after_send=handoff and outbound is not None,
    )


def runnable(jobs: list[JobView], messages: dict[int, MsgView], now: datetime) -> list[JobView]:
    """One conversation at a time, in message order. Other conversations stay free."""
    ready: list[JobView] = []
    for job in jobs:
        if job.status != "queued" or job.run_after > now:
            continue
        conversation_id = messages[job.message_id].conversation_id
        blocked = False
        for other in jobs:
            if other.id == job.id:
                continue
            if messages[other.message_id].conversation_id != conversation_id:
                continue
            if other.status == "running":
                blocked = True
                break
            earlier_message = messages[other.message_id].id < messages[job.message_id].id
            same_message_earlier_job = (
                messages[other.message_id].id == messages[job.message_id].id and other.id < job.id
            )
            if other.status in ("queued", "running") and (earlier_message or same_message_earlier_job):
                blocked = True
                break
        if not blocked:
            ready.append(job)
    ready.sort(key=lambda job: (messages[job.message_id].id, job.id))
    return ready
