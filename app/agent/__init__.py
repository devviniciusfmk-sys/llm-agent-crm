"""Block B: the agent. It has no database and no write tool, it only returns a result."""

from __future__ import annotations

from app.agent.graph import GraphAgent
from app.agent.llm import model_from_env
from contracts.interfaces import Agent


def create_agent() -> Agent:
    """Mount point for app.wiring. A missing provider shows up as AgentUnavailable on answer()."""
    return GraphAgent(model_from_env())
