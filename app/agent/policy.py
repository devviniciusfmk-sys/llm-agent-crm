"""Proposal policy for block B2.

B1 owns ``app/agent/__init__.py`` and ``create_agent()``. Before that result
leaves the agent, B1 calls ``evaluate_intent`` and ``apply_policy``.

Won, lost and discounts never leave. The agent does not propose ``set_owner``
in v1. ``before`` and ``after`` are one field: ``stage_id``, ``value_cents``
or ``owner_id``. A proposal expires only when that field changed.
"""

from __future__ import annotations

import re
import unicodedata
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
# Words that point to one language only. A word that two of them share (de, para, que, casa,
# me, no, do, plan) stays out, so it never decides.
_LANGUAGE_WORDS = {
    "pt": frozenset(
        """
        não nao você voce vocês voces eu meu minha meus seu sua com em uma um na nas nos da das
        dos ao pelo pela é são tem tenho temos estou está quero queria gostaria preciso posso pode
        podem falar fazer ajuda ajudar mostra quanto qual quais onde quando como outra outro aqui
        também muito mais isso esse essa este esta telhado orçamento orcamento preço preco proposta
        plano painel painéis paineis vendedor atendente pessoa obrigado obrigada olá oi bom boa
        dia tarde noite tudo bem então mas
        """.split()
    ),
    "es": frozenset(
        """
        ¿ ¡ el la los las una unos con en y pero del al mi mis su usted ustedes yo quiero quisiera
        necesito puedo puede pueden gustaría gustaria hablar hacer ayuda ayudar cuánto cuanto
        cuesta precio presupuesto propuesta techo paneles revisar amarillo asesor persona gracias
        hola buenos buenas días dias tardes noches tengo tiene está estoy muy también cómo dónde
        cuándo cuál
        """.split()
    ),
    "en": frozenset(
        """
        i you your my we our the this that it is are am can could would will have has need want
        please hello hi thanks thank speak talk to with for of and on about how much what when
        where does review check roof quote price proposal wait someone person agent human
        representative help know like
        """.split()
    ),
}
# "¿" and "¡" count as words: only Spanish writes them.
_WORD = re.compile(r"[^\W\d_]+|[¿¡]")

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
# A claim that something was registered. Accents are folded away before this runs.
# A loose noun (registro, orçamento, quote) is not a claim. "no" stays out of _NEGATED:
# in Portuguese it means "on", and it would undo a discount. It counts only here.
_REGISTERED_CLAIM = re.compile(
    r"("
    r"\banotei\b"
    r"|\bregistrei\b"
    r"|\btomei nota\b"
    r"|\banote (el|la|su) (pedido|solicitud|presupuesto|propuesta)\b"
    r"|\bregistre (el|la|su|una) \w+"
    r"|\bhe (registrado|anotado)\b"
    r"|\bdeje (la sugerencia|registrad[oa]|anotad[oa]|el pedido)\b"
    r"|\bdeixei (a sugestao|registrad[oa]|anotad[oa]|o pedido|sua proposta)\b"
    r"|\b(ficou|quedo|quedad[oa]) (registrad[oa]|anotad[oa])\b"
    r"|\batualizei\b"
    r"|\bactualice\b"
    r"|\bmovi\b"
    r"|\bencaminhei a proposta\b"
    r"|\benvie la propuesta\b"
    r"|\bcriei\b"
    r"|\bcree (el|la|su|una) (pedido|solicitud|presupuesto|propuesta|cambio)\b"
    r"|\bi(?:'ve| have)? (noted|registered|recorded|updated|moved|forwarded|created)\b"
    r"|\bleft the suggestion\b"
    r"|\bforwarded the proposal\b"
    r"|\b(pedido|proposta|propuesta|solicitud|request|proposal)"
    r" (foi |fue |esta |is |was )?"
    r"(registrad[oa]|anotad[oa]|atualizad[oa]|movid[oa]|encaminhad[oa]|criad[oa]|registered|noted|updated|moved|forwarded|created)\b"
    r"|\bfoi (atualizad[oa]|movid[oa]|encaminhad[oa]|registrad[oa]|criad[oa])\b"
    r"|\bfue (actualizad[oa]|movid[oa]|enviad[oa]|registrad[oa]|cread[oa])\b"
    r"|\bwas (updated|moved|forwarded|registered|created)\b"
    r")",
    re.IGNORECASE,
)
_NO_BEFORE = re.compile(r"\bno\b", re.IGNORECASE)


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
    language: str | None = None,
) -> PolicyOutcome:
    """Return the only result that may leave the agent."""
    spoken = handoff_language(language, history)
    informed = language if language in _HANDOFF_REPLY else None
    if intent == "opt_out":
        return _silent(intent, source_chunk_ids, handoff=False, language=informed)
    if intent == "human_handoff":
        return _silent(intent, (), handoff=True, reply=_handoff_reply(spoken), language=informed)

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
            reply = _PROPOSAL_ACK[spoken]
    # Every change was dropped: do not confirm a proposal that will not exist.
    # With no change request, a claim that something was registered is a handoff.
    # The list is not every wording. A denial in the same clause still goes out.
    if drafts and not kept:
        reply = _handoff_reply(spoken)
        handoff = True
    elif not drafts and _known_confirmation(reply):
        reply = _handoff_reply(spoken)
        handoff = True

    result = AgentResult(
        intent=intent,
        reply=reply,
        source_chunk_ids=source_chunk_ids,
        changes=tuple(kept),
        follow_up_title=follow_up_title,
        follow_up_in_hours=follow_up_in_hours,
        handoff=handoff,
        language=informed,
    )
    return PolicyOutcome(result=result, proposals=tuple(records), discarded=tuple(discarded))


@dataclass(frozen=True)
class _Decision:
    change: ProposedChange | None = None
    record: ProposalRecord | None = None
    reason: str | None = None


def customer_language(text: str | None) -> Literal["pt", "es", "en"]:
    """Language of the customer message when the model did not say, read from all its words.

    Spanish or English needs more than twice the Portuguese words and at least two of its own,
    unless the message is that single word. Anything in doubt is Portuguese.
    """
    words = _WORD.findall(unicodedata.normalize("NFC", text or "").casefold())
    score = {name: sum(word in known for word in words) for name, known in _LANGUAGE_WORDS.items()}
    best, other = ("es", "en") if score["es"] >= score["en"] else ("en", "es")
    enough = score[best] >= 2 or (len(words) == 1 and score[best] == 1)
    if enough and score[best] > score[other] and score[best] > 2 * score["pt"]:
        return best
    return "pt"


def handoff_language(language: str | None, history: Sequence[Turn]) -> str:
    """A language that was given wins. Otherwise read the customer message."""
    if language in _HANDOFF_REPLY:
        return language
    for turn in reversed(history):
        if turn.author == "customer":
            return customer_language(turn.body)
    return "pt"


def _handoff_reply(language: str | None) -> str:
    return _HANDOFF_REPLY.get(language or "", _HANDOFF_REPLY["pt"])


def _fold(text: str | None) -> str:
    """Drop accents and case so the claim list does not depend on either."""
    normalized = unicodedata.normalize("NFD", text or "")
    without_marks = "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")
    return without_marks.casefold()


def _known_confirmation(text: str | None) -> bool:
    """True when the reply claims that something was registered.

    Capitals and accents do not matter. A denial in the same clause, including Spanish
    ``no`` immediately before the claim, lets the text through. A loose word does not match.
    """
    folded = _fold(text)
    for match in _REGISTERED_CLAIM.finditer(folded):
        window = _same_clause_before(folded, match.start())
        if _NEGATED.search(window) or _NO_BEFORE.search(window):
            continue
        return True
    return False


def handoff_when_unrecorded(customer_text: str | None, language: str | None = None) -> str:
    """Handoff sentence when a requested change was not stored.

    The model reply is not consulted. The caller decides from the save result.
    A language the agent already resolved wins. Otherwise the customer message is read.
    """
    if language in _HANDOFF_REPLY:
        return _handoff_reply(language)
    return _handoff_reply(customer_language(customer_text))


def _silent(
    intent: Intent,
    source_chunk_ids: tuple[int, ...],
    *,
    handoff: bool,
    reply: str | None = None,
    language: str | None = None,
) -> PolicyOutcome:
    result = AgentResult(
        intent=intent,
        reply=reply,
        source_chunk_ids=source_chunk_ids,
        changes=(),
        handoff=handoff,
        language=language if language in _HANDOFF_REPLY else None,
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
