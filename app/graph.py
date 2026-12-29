"""Shared conversation rules for the queue and the in-memory adapter."""
from __future__ import annotations

from functools import cache

from langgraph.graph import END, StateGraph

from .intent import classify_intent
from .responder import generate_reply
from .state import AgentState, Lead, LeadStage


@cache
def build_graph():
    graph = StateGraph(AgentState)
    graph.add_node("classify_intent", classify_intent)
    graph.add_node("generate_reply", generate_reply)
    graph.set_entry_point("classify_intent")
    graph.add_edge("classify_intent", "generate_reply")
    graph.add_edge("generate_reply", END)
    return graph.compile()


def decide_turn(*, message: str, name: str, opted_out: bool, mode: str) -> dict:
    if opted_out:
        return {"intent": "opt_out", "reply": None, "escalate": True}
    if mode == "human":
        intent = classify_intent({"inbound_message": message})["intent"]
        return {"intent": intent, "reply": None, "escalate": False}
    result = build_graph().invoke({"inbound_message": message, "lead": {"name": name}})
    return {k: result[k] for k in ("intent", "reply", "escalate")}


def process_message(crm, phone: str, message: str, name: str | None = None) -> dict:
    lead = crm.get_by_phone(phone)
    if lead is None:
        lead = crm.upsert(Lead(id="", phone=phone, name=name or "", stage=LeadStage.NEW,
                               history=[], tags=[]))
    crm.append_history(lead["id"], "user", message)
    result = decide_turn(message=message, name=lead["name"], opted_out=bool(lead.get("opted_out_at")),
                         mode=lead.get("mode", "agent"))
    if result["reply"]:
        crm.append_history(lead["id"], "assistant", result["reply"])
    if result["intent"] == "opt_out":
        crm.opt_out(lead["id"])
    if result["escalate"]:
        crm.set_mode(lead["id"], "human")
    if result["intent"] == "sales_interest" and result["reply"]:
        crm.set_stage(lead["id"], LeadStage.QUALIFYING)
    return result
