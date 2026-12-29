"""Shared agent state and lead domain model."""
from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, NotRequired, TypedDict


class LeadStage(StrEnum):
    NEW = "new"
    QUALIFYING = "qualifying"
    FOLLOW_UP = "follow_up"
    WON = "won"
    LOST = "lost"


class Lead(TypedDict):
    id: str
    phone: str
    name: str
    stage: LeadStage
    history: list[dict[str, str]]
    tags: list[str]
    mode: NotRequired[str]
    opted_out_at: NotRequired[datetime]


class AgentState(TypedDict):
    """State flowing through the LangGraph graph."""
    lead: Lead
    inbound_message: str
    intent: str
    reply: str
    confidence: float
    escalate: bool
    tool_results: Annotated[list[dict[str, Any]], lambda a, b: a + b]
