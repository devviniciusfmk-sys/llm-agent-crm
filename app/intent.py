"""Intent classification node — deterministic rules first, LLM fallback."""
from __future__ import annotations

import re
import unicodedata

from .state import AgentState

STOP_VERB = r"(?:parar(?:em)?|parem?|sair|descadastr\w*|stop|unsubscribe|remov(?:er|e|a|am)|cancel(?:ar|a|e|em))"
# These forms are commands only with a stop-related complement ("quanto sai"
# and "para que serve" are ordinary questions).
LIST_REMOVAL_VERB = r"(?:tir(?:a|e|em|ar)|exclu(?:i|a|am|ir)|remov(?:e|a|am|er))"
LIST_SOURCE = r"(?:da|dessa|desta|daquela|de) (?:(?:uma|sua|vossa) )?lista"
SELF_REMOVAL = re.compile(rf"\bme {LIST_REMOVAL_VERB} {LIST_SOURCE}\b")

SPOKEN_COMMAND = re.compile(
    r"^(?:por favor )?para(?: agora| por favor)?$|\bpara com isso\b"
    r"|\bsai da (?:minha |nossa )?conversa\b"
    r"|\b(?:tira|exclui) (?:da (?:sua )?lista|meu (?:numero|contato))\b"
    r"|^(?:por favor )?me (?:tira|exclui)$"
)
STOP_SIGNAL = re.compile(rf"\b{STOP_VERB}\b|\bpara de (?:me )?(?:enviar|mandar)\b")
NEGATED_STOP = re.compile(
    rf"\b(?:nao (?:quero |vou )?|don't (?:want to )?|no quiero )(?:me )?(?:{STOP_VERB}|{LIST_REMOVAL_VERB})\b"
)
# Remove only a stop verb with an explicitly unrelated object. A second request
# in the same message still goes through the normal opt-out decision.
OTHER_ACTION = re.compile(
    r"\b(?:cancel(?:ar|a|e|em)|remove[r]?) (?:(?:o|a|um|uma|meu|minha|esse|essa) )?"
    r"(?:pedido|boleto|compra|pagamento|item)\b"
    r"|\bsair de casa\b|\bpreciso sair agora\b|\bparar (?:no posto|de perder vendas)\b"
)
COMMAND = re.compile(
    rf"(?:^|\b(?:quero|vou|pode|please|por favor) ){STOP_VERB}"
    r"(?: (?:agora|now|please|por favor|obrigad[oa]))*$"
)
CONTACT_REQUEST = re.compile(
    r"\b(?:sair|remove[r]?|tira|exclui|descadastrar|cancela[r]?|stop) "
    r"(?:(?:me|da|desta|dessa|deste|desse|meu|minha|o|a) )*"
    r"(?:lista|cadastro|inscricao|mensage(?:m|ns)|messages?)\b"
    rf"|\b{LIST_REMOVAL_VERB} (?:o )?meu (?:numero|contato)\b"
)
STOP_DELIVERY = re.compile(
    r"\b(?:parar(?:em)?|para|parem?) de (?:me )?(?:enviar|mandar|receber)"
    r"(?:$| (?:por favor|isso|(?:(?:mais|essas|estas|as) )*mensage(?:m|ns))\b)"
    r"|\bstop (?:sending (?:me )?messages?|messaging me|texting me)\b"
)
DECLINE_MESSAGES = re.compile(
    r"\bnao (?:(?:me )?mande mais|quero mais receber|quero receber mais) (?:mensage(?:m|ns)|nada)\b"
    r"|\bchega de mensage(?:m|ns)\b"
)
# In "quero parar de enviar", the customer is the sender. Receiving messages
# or asking us to stop sending to them expresses a different intent.
CUSTOMER_SENDS = re.compile(
    r"\b(?:quero|queria|pretendo|preciso|gostaria de) parar de (?:enviar|mandar)\b"
)
PRODUCT_CONTEXT = re.compile(r"\b(?:sistema|automatiz\w*|manualmente|na mao|fora do horario|uma a uma|crm|duplicad[oa]s?|depois de importar)\b")


def stop_intent(message: str) -> str | None:
    text = unicodedata.normalize("NFKD", message.casefold())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = " ".join(re.findall(r"[\w']+", text))
    if DECLINE_MESSAGES.search(text):
        return "opt_out"
    # A warning such as "se não parar de mandar mensagens" is a stop request.
    text = re.sub(r"\bse (?:voces? )?nao (?=parar(?:em)? de )", "", text)
    text = OTHER_ACTION.sub(" ", NEGATED_STOP.sub(" ", text))
    spoken = SPOKEN_COMMAND.search(text) or SELF_REMOVAL.search(text)
    if not spoken and not STOP_SIGNAL.search(text):
        return None
    if CUSTOMER_SENDS.search(text) or PRODUCT_CONTEXT.search(text):
        return "stop_review"
    if spoken or COMMAND.search(text) or STOP_DELIVERY.search(text):
        return "opt_out"
    if re.search(r"\b(?:me descadastrar|unsubscribe)\b", text):
        return "opt_out"
    if CONTACT_REQUEST.search(text):
        return "opt_out"
    return "stop_review"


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

    decision = stop_intent(msg)
    if decision:
        return {"intent": decision, "confidence": 0.99 if decision == "opt_out" else 0.4}
    if HUMAN_REQUEST.search(msg):
        return {"intent": "human_handoff", "confidence": 0.95}
    if SUPPORT_SIGNAL.search(msg):
        return {"intent": "support", "confidence": 0.85}
    if BUY_SIGNAL.search(msg):
        return {"intent": "sales_interest", "confidence": 0.85}

    if re.search(r"\bd[úu]vida\b", msg, re.IGNORECASE):
        return {"intent": "support", "confidence": 0.85}

    return {"intent": "unclear", "confidence": 0.40}
