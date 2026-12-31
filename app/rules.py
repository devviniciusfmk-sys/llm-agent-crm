"""Fixed rules that run before the agent. No LLM and no database."""
from __future__ import annotations

import re
import unicodedata
from typing import Literal

STOP_VERB = (
    r"(?:parar(?:em)?|parem?|sair|descadastr\w*|stop|unsubscribe|remov(?:er|e|a|am)|"
    r"cancel(?:ar|a|e|em))"
)
LIST_REMOVAL_VERB = r"(?:tir(?:a|e|em|ar)|exclu(?:i|a|am|ir)|remov(?:e|a|am|er))"
LIST_SOURCE = r"(?:da|dessa|desta|daquela|de) (?:(?:uma|sua|vossa) )?lista"
SELF_REMOVAL = re.compile(rf"\bme {LIST_REMOVAL_VERB} {LIST_SOURCE}\b")

# "para" and "sai" are commands only on their own or with a stop complement.
# "quanto custa para..." and "quanto sai" stay with the agent.
SPOKEN_COMMAND = re.compile(
    r"^(?:por favor )?para(?: agora| por favor)?$|\bpara com isso\b"
    r"|\bsai da (?:minha |nossa )?conversa\b"
    r"|\b(?:tira|exclui) (?:da (?:sua )?lista|meu (?:numero|contato))\b"
    r"|^(?:por favor )?me (?:tira|exclui)$"
)
STOP_SIGNAL = re.compile(rf"\b{STOP_VERB}\b|\bpara de (?:me )?(?:enviar|mandar)\b")
NEGATED_STOP = re.compile(
    rf"\b(?:nao (?:quero |vou )?|don't (?:want to )?|no quiero )(?:me )?"
    rf"(?:{STOP_VERB}|{LIST_REMOVAL_VERB})\b"
)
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
    r"\bnao (?:(?:me )?mande mais|quero mais receber|quero receber mais) "
    r"(?:mensage(?:m|ns)|nada)\b"
    r"|\bchega de mensage(?:m|ns)\b"
)
# "quero parar de enviar" means the customer is the sender, not a request to leave.
CUSTOMER_SENDS = re.compile(
    r"\b(?:quero|queria|pretendo|preciso|gostaria de) parar de (?:enviar|mandar)\b"
)
PRODUCT_CONTEXT = re.compile(
    r"\b(?:sistema|automatiz\w*|manualmente|na mao|fora do horario|uma a uma|"
    r"crm|duplicad[oa]s?|depois de importar)\b"
)
HUMAN_REQUEST = re.compile(
    r"\b(falar com (um|uma) (atendente|humano|pessoa|vendedor)|atendente|"
    r"human|agent|representative)\b",
    re.IGNORECASE,
)
MEDIA_BODY = {"[audio]", "[image]", "[sticker]"}


def _plain(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.casefold())
    without_marks = "".join(ch for ch in folded if not unicodedata.combining(ch))
    return " ".join(re.findall(r"[\w']+", without_marks))


def _stop_decision(text: str) -> Literal["opt_out", "stop_review"] | None:
    words = _plain(text)
    if DECLINE_MESSAGES.search(words):
        return "opt_out"
    # "se não parar de mandar" is still a request to stop.
    words = re.sub(r"\bse (?:voces? )?nao (?=parar(?:em)? de )", "", words)
    words = OTHER_ACTION.sub(" ", NEGATED_STOP.sub(" ", words))
    spoken = SPOKEN_COMMAND.search(words) or SELF_REMOVAL.search(words)
    if not spoken and not STOP_SIGNAL.search(words):
        return None
    if CUSTOMER_SENDS.search(words) or PRODUCT_CONTEXT.search(words):
        return "stop_review"
    if spoken or COMMAND.search(words) or STOP_DELIVERY.search(words):
        return "opt_out"
    if re.search(r"\b(?:me descadastrar|unsubscribe)\b", words):
        return "opt_out"
    # "descadastrar meu número" is a personal exit, not a question about the CRM.
    if re.search(r"\bdescadastr\w* (?:o )?meu (?:numero|contato|cadastro)\b", words):
        return "opt_out"
    if CONTACT_REQUEST.search(words):
        return "opt_out"
    return "stop_review"


def fixed_rule(text: str) -> Literal["opt_out", "human_handoff"] | None:
    """Return a decision the worker must honor before calling the agent.

    opt_out records the exit and blocks later automatic messages.
    human_handoff calls a person and does not unsubscribe.
    None leaves sales, support and ordinary questions to the agent.
    """
    if text.strip().casefold() in MEDIA_BODY:
        return "human_handoff"
    decision = _stop_decision(text)
    if decision == "opt_out":
        return "opt_out"
    if decision == "stop_review" or HUMAN_REQUEST.search(text):
        return "human_handoff"
    return None
