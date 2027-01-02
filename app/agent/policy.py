"""Policy for proposed deal changes.

The agent calls ``evaluate_intent`` and ``apply_policy`` before returning a result.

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
_FOLLOW_UP_ACK = {
    "pt": "Registrei o retorno para a equipe.",
    "es": "Registré el seguimiento para el equipo.",
    "en": "I recorded the follow-up for the team.",
}
_BOTH_ACK = {
    "pt": "Anotei o pedido para uma pessoa confirmar e registrei o retorno.",
    "es": "Anoté el pedido para que una persona lo confirme y registré el seguimiento.",
    "en": "I noted the request for a person to confirm and recorded the follow-up.",
}
_REST = {
    "pt": " O restante vai para uma pessoa da equipe.",
    "es": " El resto pasa a una persona del equipo.",
    "en": " The rest goes to a person on the team.",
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
# Shape of a confirmation, not a closed verb list. Accents are folded except _CLAIM_ACCENT.
# "no" stays out of _NEGATED: in Portuguese it means "on".
_OBJ = (
    r"(?:pedid|propost|propuest|orcament|presupuest|cotaca|cotizacion|solicitaca|solicitud|mudanc"
    r"|cambi|descont|descuent|cadastr|dad|dat|visit|retorn|reserv|horari|cit|agendament|informac"
    r"|contat|contact|telefon|enderec|direccion|interess?|chamad|cas|instalac|request|proposal|quot"
    r"|order|chang|discount|detail|appointment|booking|address|information|info|phone|registration"
    r"|ticket|case)(?:[aoe]s?|ao|oes|iones|on|es|s)?"
)
_POSS = r"(?:seus?|suas?|sus?|tus?|teus?|tuas?|your)"
_DET = rf"(?:{_POSS}|os?|as?|el|l[ao]s?|uma?|una?|the|an|this|that|ess[ea]|est[ea]|tudo|todo|everything|it)"
_ADV = r"(?:\s+(?:ja|ya|now|already|agora|ahora|just|all|tambem|tambien|also))*"
_P_PT = (
    r"(?!pensad|projetad|disenad|desenhad|testad|probad|certificad|obrigad|interessad|incluid"
    r"|indicad|recomendad|limitad|adequad|quebrad|danificad)\w{2,}(?:ad|id)[oa]s?"
    r"|feit[oa]s?|salv[oa]s?|abert[oa]s?|hech[oa]s?|puest[oa]s?|abiert[oa]s?|pront[oa]s?|list[oa]s?"
)
_P_EN = (
    r"(?!need|test|certifi|build|includ|limit|locat|bas|design|requir|recommend|interest|damag)"
    r"\w{2,}ed|sent|made|put|set|done"
)
_PART = rf"(?:{_P_PT}|{_P_EN})"
_REC = (
    r"(?:registrad|anotad|agendad|enviad|confirmad|reservad|marcad|encaminhad|atualizad|actualizad"
    r"|guardad|concluid|criad|cread)[oa]s?|registered|confirmed|booked|scheduled|submitted|saved|recorded"
)
_AUX = (
    r"(?:foi|foram|fico(?:u|aram)|esta|estao|estan|fue|fueron|quedo|quedaron|ha sido|han sido|was|were"
    r"|(?:has|have)(?: already| now| just)? been|is now|are now)"
)
_READ = (
    r"(?:sei|hei|gostei|falei|encontrei|achei|verifiquei|consultei|chequei|conferi|entendi|li|vi"
    r"|calculei|analisei|expliquei|terei|serei|poderei|precisarei)"
)
_READ_EN = (
    r"(?:checked|looked|reviewed|need|needed|wanted|noticed|received|understood|searched|compared"
    r"|used|based)"
)
_REGISTERED_CLAIM = re.compile(
    "|".join(
        [
            rf"\b(?!{_READ}\b)\w{{2,}}ei\s+{_DET}\b",
            rf"\b(?!{_READ}\b)\w{{2,}}ei\s+{_OBJ}\b",
            rf"\b(?:movi|abri|pedi|transferi|inseri|defini|conclui)\s+(?:{_DET}|{_OBJ})\b",
            r"\b(?:acabei|acabamos|acabo)\s+de\s+\w{2,}[aeio]r\b",
            r"\btomei nota\b",
            r"\btome nota\b",
            rf"\b(?:deixei|deje)\s+(?:(?:tudo|todo|{_DET}(?:\s+{_OBJ})?)\s+)?{_PART}\b",
            r"\b(?:deixei|deje)\s+(?:a sugestao|la sugerencia)\b",
            rf"(?<!que )(?<!que eu )(?<!que yo )\b(?:apunt|pas|program|registr|anot|cre|actualic|apliqu|envi|agend|guard|cambi|reenvi|reserv|agregu|confirm|solicit)e\s+{_DET}\b",
            r"\b(?:le|te|lhe)\s+(?:he\s+)?(?:apunt|registr|anot|envi|agend|program|reserv|guard)(?:e|ado)\b",
            r"\b(?:he|hemos)\s+(?!revisado|encontrado|consultado|visto|entendido|leido)(?:\w{2,}[ai]do|hecho|puesto|abierto)\b",
            r"\bse\s+(?:ha\s+|han\s+)?(?:registr|envi|cre|agend|guard|anot|actualiz|confirm|program|reserv)(?:o|aron|ado)\b",
            rf"\b(?:i|we)(?:\s+have|'ve)?{_ADV}\s+(?!{_READ_EN}\b)(?:{_P_EN})\b",
            r"\b(?:gone|went) ahead\b",
            rf"\b{_OBJ}(?:\s+\w+)?{_ADV}\s+{_AUX}{_ADV}\s+{_PART}\b",
            rf"\b(?:esta|ficou|quedo)\s+(?:tudo|todo)\s+{_PART}\b",
            rf"\b(?:ficou|quedo)\s+{_PART}\b",
            rf"\byour\s+{_OBJ}\s+(?:is|are){_ADV}\s+(?:{_P_EN}|ready|on its way|in our system|in the queue|with the team)\b",
            rf"\b{_POSS}\s+{_OBJ}(?:\s+\w+)?{_ADV}\s+esta{_ADV}\s+(?:na fila|com a equipe|no sistema|em andamento|a caminho|en la cola|con el equipo|en el sistema|en camino)\b",
            rf"\b{_OBJ}\s+(?:{_REC})\s*(?=[.!;,]|$)",
            rf"(?:^|[.!?;,:\n])[^\S\n]*(?:ja |ya )?(?:tudo |todo |all )?(?:{_REC})\s*(?=[.!]|$)",
        ]
    )
)
# Accented preterite only. "reservé" is a claim; "reserve" is not.
# Function words ending in an accented vowel are not past-tense verbs.
# Match the whole word so longer verbs keep their original treatment.
_CLAIM_ACCENT = re.compile(
    r"\b(?!(?:até|daí|aí|aquí|allí|ahí|así|porqué)\b)"
    r"(?!qu[eé]|caf[eé]|encontré|revisé|consulté|verifiqué|busqué|hablé|\w+[aei]ré\b)"
    r"\w{2,}[éí]\s+(?:su|sus|tu|tus|el|la|los|las|un|una|seus?|suas?|os?|as?|uma?)\b"
)
_CLAIM_NEG = re.compile(
    r"\b(?:nao|sem|not|without|nunca|never|sin|nenhuma?|ningun|ninguna|cannot|\w+n't)\b"
    rf"|\bno\s+(?:(?:le|te|se|lo|la|he|hemos|ha|han|fue|esta|quedo|pude|puedo)\s+)*$"
    rf"|\bno\s+(?:se|le|he|ha|{_OBJ})\b"
)
_CLAIM_IF = re.compile(
    r"\b(?:if|when|once|after|before|se|si|quando|cuando|depois|antes|despues)\b"
)
_CLAIM_EDGE = re.compile(r"[.!?;:,\n]|\b(?:mas|pero|but)\b")
# Courtesy uses a negation word but does not deny the registration.
_COURTESY = re.compile(
    r"\b(?:nao se preocup\w+|no (?:se|te) preocup\w+|don't worry|not to worry|no worries|no problem"
    r"|sem problemas?|sin problemas?|nao (?:precisa|e preciso|e necessario) (?:se preocupar|fazer (?:mais )?nada)"
    r"|no (?:hace falta|necesita|tiene que) (?:preocuparse|hacer (?:mas )?nada|hacer nada mas)"
    r"|(?:you )?(?:don't need to|no need to) (?:worry|do anything(?: else)?)"
    r"|sem (?:custo|compromisso|duvida|falta|erro)|sin (?:costo|compromiso|duda|falta)"
    r"|without (?:any )?(?:issues?|problems?|doubt))\b"
)
# v3.1 adds shapes. It does not replace the patterns above.
_OBJ2 = (
    rf"(?:{_OBJ}|interest|interes|preferencias?|preferences?|valor(?:es)?|precos?|precios?"
    r"|prices?|amount|quantidades?|cantidad(?:es)?|quantity)"
)
_VB = (
    r"(?:registr|anot|envi|encaminh|agend|marc|salv|confirm|reserv|atualiz|actualiz|alter|modific"
    r"|guard|solicit|mand|pas|pass|repass|reenvi|program|cri|cre)"
)
_VB_EN = (
    r"(?:register|submit|send|save|record|book|schedule|confirm|forward|pass|request|update|place"
    r"|log|create|change)"
)
_REC2 = (
    rf"(?:{_VB}ad[oa]s?|salv[oa]s?|inclu?id[oa]s?|registered|submitted|sent|saved|recorded|booked"
    r"|scheduled|confirmed|forwarded|passed|requested|updated|changed|placed|logged|noted|created)"
)
_MID = (
    r"(?:\s+(?:agora mesmo|ahora mismo|just now|right now|com sucesso|con exito|\w+mente"
    r"|successfully|officially|personally|safely|ja|ya|agora|ahora|now|already|just|tambem"
    r"|tambien|also))*"
)
_TEAM = (
    r"(?:(?:a|o|el|la|the|our|noss[ao]|nuestr[ao])\s+)?(?:sales\s+)?"
    r"(?:equipe|equipo|time|team|setor|vendas|ventas|sales)"
)
_CLAIM_MORE = re.compile(
    "|".join(
        [
            rf"\b{_OBJ2}(?:\s+{_POSS})?{_MID}\s+{_AUX}{_MID}\s+{_REC2}\b",
            rf"\b{_AUX}{_MID}\s+{_REC2}\s+{_DET}(?:\s+{_POSS})?\s+{_OBJ2}\b",
            rf"\b{_OBJ2}{_MID}\s+(?:acab(?:a|ou|o|am|aram|an|aron))\s+de\s+ser\s+{_PART}\b",
            rf"\b(?:consegui|conseguimos|pude|pudimos|logre|logramos)\s+{_VB}ar\b",
            r"\b(?:consegui|pude|logre)\s+incluir\b",
            rf"\b(?:i|we)(?:\s+(?:was|were)\s+able\s+to|(?:\s+have|'ve)?\s+managed\s+to)\s+{_VB_EN}\b",
            rf"\b(?:i|we)(?:\s+have|'ve)?{_MID}\s+{_REC2}\b",
            rf"\b(?:went|gone)(?:\s+ahead)?\s+and\s+(?:{_P_EN})\b",
            rf"\b{_OBJ2}{_MID}\s+{_REC2}{_MID}\s+(?:(?:para|ao|a|al|to)\s+{_TEAM}|com sucesso|con exito|successfully)\b",
            rf"\b{_OBJ2}(?:{_MID}\s+(?:esta|estao|estan|is|are|se encontra|se encuentra){_MID}|\s+(?:ja|ya|now|already))\s+(?:com|con|with)\s+{_TEAM}\b",
            rf"\b{_OBJ2}{_MID}\s+(?:foi|foram|fue|fueron|went|has gone)\s+(?:para|ao|a|al|to)\s+{_TEAM}\b",
            rf"\b{_POSS}\s+{_OBJ2}(?:\s+(?!(?:no|nao|not|nunca|never|nem|ainda|todavia|aun|que)\b)\w+){{1,4}}\s+{_AUX}{_MID}\s+{_REC2}\b",
            rf"\b(?:ja|ya)\s+(?:esta|foi|fue|quedo|ficou)\s+{_REC2}\b",
            rf"\b{_TEAM}{_MID}\s+(?:tem|tiene|has|recebeu|recibio|received|got){_MID}\s+{_POSS}\s+{_OBJ2}\b",
            r"\b(?:repass|mand|envi|encaminh|pass|reenvi)ei\s+(?:para|ao|aos|a)\b",
        ]
    )
)
_CLAIM_ACCENT_TO = re.compile(
    r"\b(?:mandé|envié|pasé|reenvié|remití)\s+(?:al|a la|a los|a nuestro|para)\b"
)
# Without an accent, "confirme o endereço" is a request to the customer. "registré" stays a claim.
_CLAIM_ASK = re.compile(
    r"\s*(?:apunt|pas|program|registr|anot|cre|actualic|apliqu|envi|agend|guard|cambi|reenvi|reserv"
    r"|agregu|confirm|solicit)e\s"
)
_CLAIM_OFFER = re.compile(r"\bque (?:(?:eu|yo) )?(?:ja |ya )?$")
_CLAIM_ALREADY = re.compile(r"\b(?:ja|ya)\s+$")
# "nós" may put an article, and up to two time or manner words, before the possessive.
# Negation is not a manner word. _ADV itself stays as it is.
_WE_AR = (
    r"(?:registr|anot|envi|encaminh|atualiz|agend|marc|cri|salv|confirm|reserv|actualiz|guard"
    r"|program|solicit|alter|modific|remarc|reagend|mand|repass|pass|pas)"
)
_WE_IR = r"(?:inclu|abr|inser|conclu)"
_ART = r"(?:los|las|os|as|el|la|lo|o|a)"
_WE_GAP_WORD = (
    r"(?:hoje|ontem|amanha|agora|ahora|ja|ya|cedo|tarde|logo|entao|depois|antes|sempre|aqui|ali"
    r"|bem|mal|assim|muito|rapido|devagar|mesmo|just|now|already|also|tambem|tambien|\w+mente)"
)
_WE_GAP = rf"(?:\s+{_WE_GAP_WORD}){{0,2}}"
_CLAIM_WE = re.compile(
    rf"\b(?:{_WE_AR}amos|{_WE_IR}imos){_WE_GAP}\s+(?:{_ART}\s+)?{_POSS}\b"
)
# A comma splits clauses, so the offer is read from the whole sentence.
_CLAIM_WE_EDGE = re.compile(r"[.!?\n]")
_CLAIM_WE_WORRY = re.compile(r"[^\S\n]*(?:se|si)\s+preocup")
_CLAIM_WE_SE = re.compile(r"[^\S\n]*(?:se|si)\b")
_CLAIM_WE_WHEN = re.compile(r"[^\S\n]*(?:quando|cuando|assim que)\b")
_WE_JA = re.compile(r"\b(?:ja|ya)\b")
_WE_JA_BEFORE = re.compile(r"\b(?:ja|ya)[^\S\n]*$")
_WE_SKIP = frozenset(
    {
        "voce", "voces", "ele", "ela", "eles", "elas", "eu", "nos", "a", "o", "os", "as",
        "um", "uma", "tu", "usted", "ustedes", "lo", "la", "los", "las", "me", "te", "lhe",
        "the", "you", "we", "they", "que", "de", "do", "da", "dos", "das", "para", "pra",
        "com", "em", "no", "na", "seu", "sua", "seus", "suas", "su", "sus", "mi",
    }
)
_WE_FUTURE = re.compile(
    r"^(?:quiser(?:em|mos)?|puder(?:em|mos)?|souber(?:em|mos)?|tiver(?:em|mos)?|"
    r"fizer(?:em|mos)?|vier(?:em|mos)?|for(?:em|mos)?|der(?:em|mos)?|estiver(?:em|mos)?|"
    r"houver(?:em|mos)?|vai|vao|ira|irao|vamos|iremos|\w*(?:ar|er|ir)(?:mos)?|"
    r"\w*(?:ar|er|ir)ia[ms]?|\w*(?:ar|er|ir)iam)$"
)
_WE_PAST = re.compile(
    r"(?:ou|ei|eu|iu|aram|eram|iram|aste|este|iste|amos|emos|imos)$"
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
    language: str | None = None,
    customer_request: str | None = "none",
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
        unstored=len(discarded),
        # Absent stays absent. Only the three words are kept, and a caller that omits the
        # argument is code, so it stays "none".
        customer_request=(
            customer_request if customer_request in ("none", "change", "follow_up", None) else None
        ),
    )
    return PolicyOutcome(result=result, proposals=tuple(records), discarded=tuple(discarded))


@dataclass(frozen=True)
class _Decision:
    change: ProposedChange | None = None
    record: ProposalRecord | None = None
    reason: str | None = None


_PT_PHRASE = re.compile(r"\b(?:vale a pena|será que)\b")


def customer_language(text: str | None) -> Literal["pt", "es", "en"]:
    """Language of the customer message when the model did not say, read from all its words.

    Spanish or English needs more than twice the Portuguese words and at least two of its own,
    unless the message is that single word. Keep Portuguese cues in mixed messages.
    If no language stands out, use English.
    """
    words = _WORD.findall(unicodedata.normalize("NFC", text or "").casefold())
    score = {name: sum(word in known for word in words) for name, known in _LANGUAGE_WORDS.items()}
    best, other = ("es", "en") if score["es"] >= score["en"] else ("en", "es")
    enough = score[best] >= 2 or (len(words) == 1 and score[best] == 1)
    if enough and score[best] > score[other] and score[best] > 2 * score["pt"]:
        return best
    if score["pt"]:
        return "pt"
    language = notice_language(text)
    if language:
        return language
    # Spanish shares these words, so the phrase only settles a tie.
    plain = unicodedata.normalize("NFC", text or "").casefold()
    return "pt" if _PT_PHRASE.search(plain) else "en"


# Additional cues for short messages. A tie lets an earlier customer turn decide.
_NOTICE_WORDS = {
    "pt": _LANGUAGE_WORDS["pt"] | set("""
        parar pare parem sair descadastrar aceitam cartão prazo valor garantia instalação visita amanhã hoje agendar sim
        vir água chuva chove vazamento conserto funciona horário horas pagamento
        entrega endereço fica custa desconto financiamento aprovação disponível
        preços pagamentos parcelar parcelas crédito limpeza manutenção do no dias
        segunda terça quarta quinta sexta sábado domingo dois agendamento
        saber vale será visitar enviar queda pago revisar tarda
        teve foi já feita feito caiu estou ainda luz energia agora
    """.split()),
    "es": _LANGUAGE_WORDS["es"] | set("""
        aceptan tarjeta plazo valor garantía instalación visita mañana hoy agendar sí
        venir agua lluvia llueve gotera reparación funciona horario horas pago entrega
        dirección queda donde cuales quisiera hay tienen llamar aquí saber vale será
        dan más visitar cuando ofrecen enviar cambiar tarda tiempo trabaja atienden
        tarde descuento financiación disponible precios pagos cuotas crédito limpieza
        mantenimiento no un cita lunes martes miércoles jueves viernes sábado domingo
        hubo fue ya hecha hecho cayó todavía luz energía ahora
    """.split()),
    "en": _LANGUAGE_WORDS["en"] | set("""
        do did accept credit cards card warranty installation visit tomorrow today
        schedule yes water rain rains drips leaks leaking repair work pay payment
        delivery address cost costs open hours call send available every time
        many long takes take discount there any book booking appointment
        panels maintenance issue problem broken system working not why extra no
        monday tuesday wednesday thursday friday saturday sunday technician
    """.split()),
}


def notice_language(text: str | None) -> str | None:
    """Keep an ambiguous turn undecided so the worker can check earlier customer text."""
    words = set(_WORD.findall(unicodedata.normalize("NFC", text or "").casefold()))
    if words & {"¿", "¡"}:
        return "es"
    scores = {lang: len(words & known) for lang, known in _NOTICE_WORDS.items()}
    if any("ñ" in word or word.endswith("ción") for word in words):
        scores["es"] += 1
    if any(char in word for word in words for char in "çãõ"):
        scores["pt"] += 1
    best = max(scores, key=scores.get)
    if scores[best] > max(n for lang, n in scores.items() if lang != best):
        return best
    return None


def handoff_language(language: str | None, history: Sequence[Turn]) -> str:
    """A language that was given wins. Otherwise read the customer message."""
    if language in _HANDOFF_REPLY:
        return language
    for turn in reversed(history):
        if turn.author == "customer":
            return customer_language(turn.body)
    return "en"


def _handoff_reply(language: str | None) -> str:
    return _HANDOFF_REPLY.get(language or "", _HANDOFF_REPLY["en"])


def _fold(text: str | None) -> str:
    """Drop accents and case so the claim list does not depend on either."""
    raw = (text or "").replace("’", "'")
    normalized = unicodedata.normalize("NFD", raw)
    without_marks = "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")
    return without_marks.casefold()


def _claim_clause_before(text: str, start: int) -> str:
    before = text[:start]
    edges = list(_CLAIM_EDGE.finditer(before))
    if not edges:
        return before
    return before[edges[-1].end() :]


def _lower_keeping_accents(text: str | None) -> str:
    return unicodedata.normalize("NFC", (text or "").replace("’", "'")).casefold()


def _we_opening_is_offer(sentence: str, group: str) -> bool:
    """True when a plural claim is an offer, not a fact already done.

    "se" and "si" open an offer, except "se preocupe". "quando", "cuando" and
    "assim que" do too, but only when the next verb is future or conditional.
    "já" or "ya" next to the verb is a claim. Anything unclear is a claim.
    """
    if _WE_JA_BEFORE.search(sentence) or _WE_JA.search(group):
        return False
    if _CLAIM_WE_WORRY.match(sentence):
        return False
    if _CLAIM_WE_SE.match(sentence):
        return True
    if not _CLAIM_WE_WHEN.match(sentence):
        return False
    clause = sentence.split(",")[0]
    rest = _CLAIM_WE_WHEN.sub(" ", clause, count=1)
    for word in re.findall(r"[a-z]+", rest):
        if word in _WE_SKIP:
            continue
        if _WE_FUTURE.fullmatch(word):
            return True
        if _WE_PAST.search(word):
            return False
    return False


def _known_confirmation(text: str | None) -> bool:
    """True when the reply has the shape of a registration claim.

    The shape is a past first person, or an object with a participle. A denial or a
    condition in the same clause lets the text through. A question, or a request to the
    customer, does not match. A courtesy phrase is not a denial.
    """
    if not text or not text.strip():
        return False
    folded = _fold(text)
    accented = _lower_keeping_accents(text)
    scans = (
        (_REGISTERED_CLAIM, folded),
        (_CLAIM_MORE, folded),
        (_CLAIM_WE, folded),
        (_CLAIM_ACCENT, accented),
        (_CLAIM_ACCENT_TO, accented),
    )
    for pattern, source in scans:
        for match in pattern.finditer(source):
            group = match.group()
            lead = len(group) - len(group.lstrip(" .!?;,:\n"))
            start = match.start() + lead
            before = _fold(source[:start])
            if pattern is _CLAIM_WE:
                cuts = list(_CLAIM_WE_EDGE.finditer(before))
                sentence = before[cuts[-1].end() :] if cuts else before
                if _we_opening_is_offer(sentence, group):
                    continue
            edges = list(_CLAIM_EDGE.finditer(before))
            window = before[edges[-1].end() :] if edges else before
            bare = _COURTESY.sub(" ", window)
            asked = pattern is _REGISTERED_CLAIM and _CLAIM_ASK.match(group)
            if asked and (_CLAIM_OFFER.search(bare) or not _CLAIM_ALREADY.search(bare)):
                continue
            if _CLAIM_IF.search(bare) or _CLAIM_NEG.search(bare):
                continue
            if _CLAIM_NEG.search(bare + _fold(group.strip())):
                continue
            return True
    return False


def confirmation_for_saved(
    *,
    saved_proposals: int,
    saved_follow_up: bool,
    asked_proposals: int,
    asked_follow_up: bool,
    language: str | None = None,
    customer_text: str | None = None,
) -> tuple[str, bool]:
    """Sentence for what this transaction stored, and whether a person must take the rest.

    The model text is not an argument. A pending proposal is a request, not a finished change.
    Nothing stored becomes the handoff sentence. A rollback never calls this into the database.
    """
    spoken = language if language in _HANDOFF_REPLY else customer_language(customer_text)
    missing_proposals = max(asked_proposals, 0) - max(saved_proposals, 0)
    if missing_proposals < 0:
        missing_proposals = 0
    missing_follow_up = bool(asked_follow_up) and not saved_follow_up
    if saved_proposals <= 0 and not saved_follow_up:
        return _handoff_reply(spoken), True
    if saved_proposals > 0 and saved_follow_up:
        body = _BOTH_ACK[spoken]
    elif saved_follow_up:
        body = _FOLLOW_UP_ACK[spoken]
    else:
        body = _PROPOSAL_ACK[spoken]
    person = missing_proposals > 0 or missing_follow_up
    if person:
        body += _REST[spoken]
    return body, person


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
        customer_request="none",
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
        # The worker opens the card in New and files this move as still pending.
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


def forbidden_claim(text: str) -> bool:
    """A direct agent or a retrieved quote cannot override the business rules."""
    return _reply_must_stop(text) or _known_confirmation(text)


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
