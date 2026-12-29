"""Composition root: hands each block the real neighbour, or a fake while it has not joined."""
from __future__ import annotations

import importlib
import importlib.util
import os
from functools import lru_cache
from typing import Any

from app import fakes
from contracts.interfaces import Agent, Search

# Modules that each expose a `router`, mounted in this order.
ROUTERS = ("app.inbound.routes", "app.api.reads", "app.api.actions", "app.api.live")


def exists(module: str) -> bool:
    parts = module.split(".")
    # find_spec raises when a parent package is missing, so walk down from the top.
    return all(importlib.util.find_spec(".".join(parts[:i])) for i in range(1, len(parts) + 1))


def optional(module: str, attr: str) -> Any | None:
    """None while the block has not joined. A block that joined but is broken still raises."""
    if not exists(module):
        return None
    return getattr(importlib.import_module(module), attr)


@lru_cache
def build_search() -> Search:
    """One instance for the API, the worker and the evals."""
    create = optional("app.search", "create_search")
    return create(os.environ["DATABASE_URL"]) if create else fakes.FakeSearch()


@lru_cache
def build_agent() -> Agent:
    create = optional("app.agent", "create_agent")
    return create() if create else fakes.FakeAgent()


def fake_parts() -> list[str]:
    """What is still missing. Must be empty before the evaluation."""
    needed = {
        "inbound": "app.inbound.routes",
        "rules": "app.rules",
        "worker": "app.worker.__main__",
        "agent": "app.agent",
        "search": "app.search",
        "api_reads": "app.api.reads",
        "api_actions": "app.api.actions",
        "api_live": "app.api.live",
    }
    return [name for name, module in needed.items() if not exists(module)]
