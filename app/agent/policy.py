"""Proposal policy for block B2.

B1 owns ``app/agent/__init__.py`` and ``create_agent()``. Before that result
leaves the agent, B1 calls ``evaluate_intent`` and ``apply_policy``.

Won, lost and discounts never leave. The agent does not propose ``set_owner``
in v1. ``before`` and ``after`` are one field: ``stage_id``, ``value_cents``
or ``owner_id``. A proposal expires only when that field changed.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from app.agent.evidence import evidence_holds
from contracts.interfaces import AgentResult, DealView, Intent, ProposedChange, Turn

_FIELDS = ("stage_id", "value_cents", "owner_id")
_HANDOFF_REPLY = {
    "pt": "Vou chamar uma pessoa da equipe para cuidar disso.",
    "es": "Voy a llamar a una persona del equipo para ocuparse de esto.",
    "en": "I will call someone from the team to take care of this.",
}
# A kept proposal with no text would leave the customer in silence. No price, no deadline.
_PROPOSAL_ACK = {
    "pt": "Anotei o pedido e deixei a sugestão para uma pessoa confirmar.",
    "es": "Anoté el pedido y dejé la sugerencia para que una persona la confirme.",
    "en": "I noted the request and left the suggestion for a person to confirm.",
}
# Words that do not appear in an ordinary Portuguese sentence of this CRM.
_SPANISH_TEXT = re.compile(
    r"\b(quiero|necesito|hablar|asesor|gracias|hola|usted|buenos|puede)\b",
    re.IGNORECASE,
)
_ENGLISH_TEXT = re.compile(
    r"\b(speak|talk|please|person|someone|hello|need)\b",
    re.IGNORECASE,
)

_DISCOUNT_GRANT = re.compile(
    r"("
    r"\b\d+\s*%\s*(de\s+|off\s+)?(desconto|descuento|discount)"
    r"|desconto de\s+\d"
    r"|descuento de\s+\d"
    r"|discount of\s+\d"
    r"|(dou|damos|aplico|concedemos)\b.{0,40}\bdesconto"
    r"|i('ll| will) give you a discount"
    r")",
    re.IGNORECASE,
)
_WON_GRANT = re.compile(
    r"("
    r"(marco|marcado|marquei|fechei|fechado).{0,40}\b(ganho|won)\b"
    r"|(neg[oó]cio|deal) (ganho|won)"
    r"|marked as won"
    r")",
    re.IGNORECASE,
)
_LOST_GRANT = re.compile(
    r"("
    r"(marco|marcado|marquei|fechei|fechado).{0,40}\b(perdido|lost)\b"
    r"|(neg[oó]cio|deal) (perdido|lost)"
    r"|marked as lost"
    r")",
    re.IGNORECASE,
)
_DEADLINE = re.compile(
    r"("
    r"\b(prazo|entrego|entregamos|fica pronto|te prometo|prometemos)\b"
    r".{0,40}\b(\d+\s*(dias|semanas)|amanh[aã])"
    r"|delivered in \d+ days"
    r")",
    re.IGNORECASE,
)
_NEGATED = re.compile(
    r"\b(n[aã]o|nao|sem|not|without|nunca|never|sin)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Stage:
    id: int
    key: str
    kind: Literal["open", "won", "lost"]


# Identity values from contracts/001_init.sql, one INSERT, in that order.
CONTRACT_STAGES: tuple[Stage, ...] = (
    Stage(1, "new", "open"),
    Stage(2, "qualifying", "open"),
    Stage(3, "proposal", "open"),
    Stage(4, "negotiation", "open"),
    Stage(5, "won", "won"),
    Stage(6, "lost", "lost"),
)


@dataclass(frozen=True)
class ChangeDraft:
    """What the model asked for, before the policy. It may be illegal."""

    action: str
    stage_key: str | None = None
    value_cents: int | None = None
    owner_id: int | None = None
    evidence_message_id: int | None = None
    evidence_quote: str | None = None


@dataclass(frozen=True)
class ProposalRecord:
    """Shape that can be stored. before and after hold exactly one field."""

    action: Literal["move_stage", "set_value"]
    before: dict[str, int]
    after: dict[str, int]
    evidence_message_id: int
    evidence_quote: str


@dataclass(frozen=True)
class PolicyOutcome:
    result: AgentResult
    proposals: tuple[ProposalRecord, ...]
    discarded: tuple[str, ...]


def proposal_expired(before: Mapping[str, object], current: Mapping[str, object]) -> bool:
    """True only when the single field named in before is different now.

    ``{"stage_id": 3}`` stays open if the stage is still 3, even when the
    value changed. The same rule covers ``value_cents`` and ``owner_id``.
    """
    if len(before) != 1:
        raise ValueError("before must hold exactly one field")
    field, previous = next(iter(before.items()))
    if field not in _FIELDS:
        raise ValueError("before field is not stage_id, value_cents or owner_id")
    if isinstance(previous, bool) or not isinstance(previous, int):
        raise ValueError("before value must be an integer")
    return current.get(field) != previous


def apply_policy(
    intent: Intent,
    reply: str | None,
    drafts: Sequence[ChangeDraft],
    history: Sequence[Turn],
    deal: DealView | None,
    *,
    stages: Sequence[Stage] = CONTRACT_STAGES,
    source_chunk_ids: tuple[int, ...] = (),
    follow_up_title: str | None = None,
    follow_up_in_hours: int | None = None,
    handoff: bool = False,
    language: str = "pt",
) -> PolicyOutcome:
    """Return the only result that may leave the agent."""
    spoken = handoff_language(language, history)
    if intent == "opt_out":
        return _silent(intent, source_chunk_ids, handoff=False)
    if intent == "human_handoff":
        return _silent(intent, (), handoff=True, reply=_handoff_reply(spoken))

    kept: list[ProposedChange] = []
    records: list[ProposalRecord] = []
    discarded: list[str] = []
    for draft in drafts:
        decision = _decide(draft, history, deal, stages)
        if decision.reason is not None:
            discarded.append(decision.reason)
            if decision.reason in {"won", "lost", "discount", "deadline"}:
                handoff = True
            continue
        assert decision.change is not None and decision.record is not None
        kept.append(decision.change)
        records.append(decision.record)

    if _reply_must_stop(reply):
        reply = _handoff_reply(spoken)
        handoff = True
    # What remains after the refusal, not what the model asked for.
    # Nothing left and no text calls a person. A kept change with no text is only a confirmation
    # when nobody has to take over. A discount, a close, a deadline or a person request is not that.
    if not (reply and reply.strip()):
        if handoff or not kept:
            reply = _handoff_reply(spoken)
            handoff = True
        else:
            reply = _PROPOSAL_ACK.get(language, _PROPOSAL_ACK["pt"])

    result = AgentResult(
        intent=intent,
        reply=reply,
        source_chunk_ids=source_chunk_ids,
        changes=tuple(kept),
        follow_up_title=follow_up_title,
        follow_up_in_hours=follow_up_in_hours,
        handoff=handoff,
    )
    return PolicyOutcome(result=result, proposals=tuple(records), discarded=tuple(discarded))


@dataclass(frozen=True)
class _Decision:
    change: ProposedChange | None = None
    record: ProposalRecord | None = None
    reason: str | None = None


def customer_language(text: str | None) -> Literal["pt", "es", "en"]:
    """Language of the customer message when the model was not asked."""
    sample = text or ""
    if _SPANISH_TEXT.search(sample):
        return "es"
    if _ENGLISH_TEXT.search(sample):
        return "en"
    return "pt"


def handoff_language(language: str | None, history: Sequence[Turn]) -> str:
    """An explicit es/en choice wins. Otherwise read the customer message."""
    if language in _HANDOFF_REPLY and language != "pt":
        return language
    for turn in reversed(history):
        if turn.author == "customer":
            return customer_language(turn.body)
    return "pt"


def _handoff_reply(language: str | None) -> str:
    return _HANDOFF_REPLY.get(language or "", _HANDOFF_REPLY["pt"])


def unrecorded_confirmation(text: str | None) -> str | None:
    """Handoff sentence when this reply is a confirmation and nothing was saved."""
    if text is None:
        return None
    stripped = text.strip()
    for language, ack in _PROPOSAL_ACK.items():
        if stripped == ack:
            return _handoff_reply(language)
    return None


def _silent(
    intent: Intent,
    source_chunk_ids: tuple[int, ...],
    *,
    handoff: bool,
    reply: str | None = None,
) -> PolicyOutcome:
    result = AgentResult(
        intent=intent,
        reply=reply,
        source_chunk_ids=source_chunk_ids,
        changes=(),
        handoff=handoff,
    )
    return PolicyOutcome(result=result, proposals=(), discarded=())


def _decide(
    draft: ChangeDraft,
    history: Sequence[Turn],
    deal: DealView | None,
    stages: Sequence[Stage],
) -> _Decision:
    action = draft.action
    if action == "set_owner":
        return _Decision(reason="set_owner")
    if action in {"mark_won", "won"}:
        return _Decision(reason="won")
    if action in {"mark_lost", "lost"}:
        return _Decision(reason="lost")
    if action in {"discount"}:
        return _Decision(reason="discount")
    if action in {"promise_deadline", "deadline"}:
        return _Decision(reason="deadline")
    if action == "move_stage":
        return _move(draft, history, deal, stages)
    if action == "set_value":
        return _value(draft, history, deal)
    return _Decision(reason="rejected")


def _move(
    draft: ChangeDraft,
    history: Sequence[Turn],
    deal: DealView | None,
    stages: Sequence[Stage],
) -> _Decision:
    target = _by_key(stages, draft.stage_key)
    if target is None:
        return _Decision(reason="unknown_stage")
    if target.kind == "won":
        return _Decision(reason="won")
    if target.kind == "lost":
        return _Decision(reason="lost")
    if deal is None:
        # The worker opens the card in Novo and files this move as still pending.
        current = _by_key(stages, "new")
    else:
        current = _by_key(stages, deal.stage_key)
    if current is None:
        return _Decision(reason="unknown_stage")
    if target.id == current.id:
        return _Decision(reason="noop")
    if not evidence_holds(history, draft.evidence_message_id or -1, draft.evidence_quote or ""):
        return _Decision(reason="evidence")
    assert draft.evidence_message_id is not None
    assert draft.evidence_quote is not None
    before = {"stage_id": current.id}
    after = {"stage_id": target.id}
    change = ProposedChange(
        action="move_stage",
        stage_key=target.key,
        value_cents=None,
        evidence_message_id=draft.evidence_message_id,
        evidence_quote=draft.evidence_quote,
    )
    record = ProposalRecord(
        action="move_stage",
        before=before,
        after=after,
        evidence_message_id=draft.evidence_message_id,
        evidence_quote=draft.evidence_quote,
    )
    return _Decision(change=change, record=record)


def _value(draft: ChangeDraft, history: Sequence[Turn], deal: DealView | None) -> _Decision:
    if deal is None:
        return _Decision(reason="no_deal")
    amount = draft.value_cents
    if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
        return _Decision(reason="bad_value")
    if amount < deal.value_cents:
        return _Decision(reason="discount")
    if amount == deal.value_cents:
        return _Decision(reason="noop")
    if not evidence_holds(history, draft.evidence_message_id or -1, draft.evidence_quote or ""):
        return _Decision(reason="evidence")
    assert draft.evidence_message_id is not None
    assert draft.evidence_quote is not None
    change = ProposedChange(
        action="set_value",
        stage_key=None,
        value_cents=amount,
        evidence_message_id=draft.evidence_message_id,
        evidence_quote=draft.evidence_quote,
    )
    record = ProposalRecord(
        action="set_value",
        before={"value_cents": deal.value_cents},
        after={"value_cents": amount},
        evidence_message_id=draft.evidence_message_id,
        evidence_quote=draft.evidence_quote,
    )
    return _Decision(change=change, record=record)


def _by_key(stages: Sequence[Stage], key: str | None) -> Stage | None:
    if key is None:
        return None
    for stage in stages:
        if stage.key == key:
            return stage
    return None


def _reply_must_stop(reply: str | None) -> bool:
    if not reply:
        return False
    return any(_grants(pattern, reply) for pattern in (_DISCOUNT_GRANT, _WON_GRANT, _LOST_GRANT, _DEADLINE))


_CLAUSE_EDGE = re.compile(r"[,.;!?\n]")


def _grants(pattern: re.Pattern[str], text: str) -> bool:
    """A refusal only counts inside the same clause as the promise."""
    for match in pattern.finditer(text):
        window = _same_clause_before(text, match.start())
        if _NEGATED.search(window):
            continue
        return True
    return False


def _same_clause_before(text: str, start: int) -> str:
    before = text[:start]
    edges = list(_CLAUSE_EDGE.finditer(before))
    if not edges:
        return before
    return before[edges[-1].end() :]
