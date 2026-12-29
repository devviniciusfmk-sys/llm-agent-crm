"""Intent classification node — deterministic rules first, LLM fallback."""
from __future__ import annotations

import re

from .state import AgentState

STOP_VERB = r"(?:parar|parem?|sair|descadastrar|stop|unsubscribe|remover|cancelar)"
COURTESY = r"(?:por favor|please)"
COMMAND_END = rf"(?:[\s,]+{COURTESY})?[\s.!?]*$"
OPT_OUT = re.compile(
    rf"(?:^\s*(?:{COURTESY}[\s,]+)?{STOP_VERB}{COMMAND_END}"
    rf"|\b(?:quero|vou)\s+{STOP_VERB}{COMMAND_END}"
    r"|\b(?:me descadastrar|unsubscribe|stop messages|sair da lista)\b"
    r"|\b(?:para|parem?|parar) de (?:me )?(?:mandar|enviar) (?:mais )?mensage(?:m|ns)\b"
    r"|\bparar de receber(?:\s+mensage(?:m|ns)\b|\s*$)"
    r"|\bn[ãa]o (?:me mande mais|quero mais receber) mensage(?:m|ns)\b"
    r"|\b(?:cancelar|remover) (?:meu (?:cadastro|contato|n[úu]mero)|(?:minha )?inscri[çc][ãa]o)\b)",
    re.IGNORECASE,
)
CONDITIONAL_STOP = re.compile(
    r"\bse (?:voc[êe]s? )?n[ãa]o parar(?:em)? de (?:me )?"
    r"(?:mandar|enviar) (?:mais )?mensage(?:m|ns)\b", re.IGNORECASE,
)
NEGATED_OPT_OUT = re.compile(
    r"\b(?:n[aã]o (?:quero |vou )?|don't (?:want to )?|no quiero )"
    rf"(?:me )?{STOP_VERB}\b", re.IGNORECASE,
)
HUMAN_REQUEST = re.compile(
    r"\b(falar com (um|uma) (atendente|humano|pessoa|vendedor)|atendente|"
    r"human|agent|representative)\b",
    re.IGNORECASE,
)
BUY_SIGNAL = re.compile(
    r"\b(pre[\u00e7]o|valor|quanto custa|comprar|assinar|contratar|planos?|"
    r"demonstra[\u00e7][\u00e3]o|demo)\b",
    re.IGNORECASE,
)
SUPPORT_SIGNAL = re.compile(
    r"\b(problema|erro|n[\u00e3]o funciona|bug|suporte|ajuda t[\u00e9]cnica)\b",
    re.IGNORECASE,
)


def classify_intent(state: AgentState) -> dict:
    """Rule-based intent routing. Fast, free and deterministic — the LLM only
    handles messages the rules cannot confidently bucket."""
    msg = state["inbound_message"]

    if CONDITIONAL_STOP.search(msg) or OPT_OUT.search(NEGATED_OPT_OUT.sub("", msg)):
        return {"intent": "opt_out", "confidence": 0.99}
    if HUMAN_REQUEST.search(msg):
        return {"intent": "human_handoff", "confidence": 0.95}
    if SUPPORT_SIGNAL.search(msg):
        return {"intent": "support", "confidence": 0.85}
    if BUY_SIGNAL.search(msg):
        return {"intent": "sales_interest", "confidence": 0.85}

    if re.search(r"\bd[úu]vida\b", msg, re.IGNORECASE):
        return {"intent": "support", "confidence": 0.85}

    return {"intent": "unclear", "confidence": 0.40}
