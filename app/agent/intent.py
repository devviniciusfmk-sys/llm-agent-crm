"""Label one customer message. Block A may already have stopped the turn."""

from __future__ import annotations

import re

from contracts.interfaces import Intent

_HANDOFF = re.compile(
    r"("
    r"falar com (um |uma )?(atendente|humano|pessoa|vendedor)"
    r"|hablar con (un |una )?(asesor|persona|humano|vendedor)"
    r"|talk to (a |an )?(human|person|agent|representative)"
    r"|speak to (a |an )?(human|person|agent|representative)"
    r"|\batendente\b"
    r"|\brepresentative\b"
    r")",
    re.IGNORECASE,
)
_HANDOFF_NEGATED = re.compile(
    r"\b(n[aã]o|nao|nunca|not|never|don'?t|do not)\b"
    r"(?:[^\w,.;!?\n]+\w+){0,4}[^\w,.;!?\n]+"
    r"(atendente|humano|asesor|representative|human)",
    re.IGNORECASE,
)
# Only a request to stop contact. "sair para instalar", "parar o carro" and
# "remover o painel" are ordinary solar-job talk, not an opt-out.
_OPT_OUT_BARE = re.compile(
    r"^\s*(parar|pare|sair|stop|unsubscribe|descadastrar)\s*[.!?]*\s*$",
    re.IGNORECASE,
)
_OPT_OUT_PHRASE = re.compile(
    r"("
    r"\b(descadastrar|unsubscribe)\b"
    r"|\bparar de (me )?(receber|mandar|enviar|escrever|contatar)"
    r"|\bpare de (me )?(receber|mandar|enviar|escrever|contatar)"
    r"|\bn[aã]o (me )?(mande|envia|escreva|contate) mais\b"
    r"|\bn[aã]o quero mais (mensagens|contato|recados)\b"
    r"|\b(sair|remover|remove) (meu |minha |da |do )?(lista|contato|n[uú]mero|cadastro)"
    r"|\bquero (sair|parar)\b(?!\s+(?:para|de|com|o|a|um|uma)\b)"
    r"|\bquiero salir de la lista\b"
    r"|\bno me (escribas|escriba|env[ií]es|mandes) m[aá]s\b"
    r"|\bplease stop\b"
    r"|\bstop (the )?(messages|messaging|texting|texts|sending)\b"
    r")",
    re.IGNORECASE,
)
_OPT_OUT_NEGATED = re.compile(
    r"("
    r"\b(n[aã]o|nao|nunca|jamais|never|not|don'?t|do not)\b"
    r"|\bno\s+(quiero|es|voy|deseo)\b"
    r")"
    r"(?:[^\w,.;!?\n]+\w+){0,5}[^\w,.;!?\n]+"
    r"\b(parar|pare|sair|descadastrar|unsubscribe|stop|cancelar|remover)\b",
    re.IGNORECASE,
)
_SALES = re.compile(
    r"\b("
    r"pre[cç]os?|valor(?:es)?|quanto custa|cu[aá]nto cuesta|precios?"
    r"|comprar|compra|assinar|contratar|planos?"
    r"|or[cç]amentos?|presupuestos?|propostas?|propuestas?"
    r"|buy|price|pricing|purchase|quote"
    r")\b",
    re.IGNORECASE,
)
_SUPPORT = re.compile(
    r"\b("
    r"n[aã]o funciona|no funciona|does not work|doesn'?t work"
    r"|erros?|errors?|bugs?|suporte|soporte|support"
    r"|ajuda t[eé]cnica|ayuda t[eé]cnica"
    r"|problemas?|problems?|d[uú]vidas?|dudas?|questions?"
    r")\b",
    re.IGNORECASE,
)


def evaluate_intent(text: str) -> Intent:
    """Contract label. A price question beats a generic doubt. A negated stop is not an opt-out."""
    if not text or not text.strip():
        return "other"
    if _HANDOFF.search(text) and not _HANDOFF_NEGATED.search(text):
        return "human_handoff"
    if _is_opt_out(text):
        return "opt_out"
    if _SALES.search(text):
        return "sales_interest"
    if _SUPPORT.search(text):
        return "support"
    return "other"


def _is_opt_out(text: str) -> bool:
    """True when the person asks to stop contact, not when the words are about the job."""
    if _OPT_OUT_NEGATED.search(text):
        return False
    if _OPT_OUT_BARE.search(text):
        return True
    return _OPT_OUT_PHRASE.search(text) is not None
