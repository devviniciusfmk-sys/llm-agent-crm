"""python -m app.worker. Neighbours come from app.wiring when that file exists."""
from __future__ import annotations

import importlib.util
import logging
import os
import time

from app.worker.runner import LocalSender, run_once
from app.worker.store import connect
from contracts.interfaces import AgentResult

log = logging.getLogger("app.worker")


class _StandaloneAgent:
    def answer(self, history, deal, search) -> AgentResult:
        return AgentResult(intent="other", reply="[fake agent] Message received.")


class _StandaloneSearch:
    def find(self, question: str, *, limit: int = 5):
        return []


def neighbours():
    """Use the real wiring. Only a missing file may use the standalone agent.

    An error while loading app.wiring, such as a library that is not installed,
    must stop the worker. It must not be replaced by the fake agent.
    """
    if importlib.util.find_spec("app.wiring") is None:
        log.warning("app.wiring is absent; the worker is using the standalone agent")
        return _StandaloneAgent(), _StandaloneSearch()
    from app.wiring import build_agent, build_search

    return build_agent(), build_search()


def load_fixed_rule():
    if importlib.util.find_spec("app.rules") is None:
        return None
    from app.rules import fixed_rule

    return fixed_rule


def main() -> None:
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise SystemExit("DATABASE_URL is required")
    agent, search = neighbours()
    rule = load_fixed_rule()
    sender = LocalSender()
    while True:
        with connect(database_url) as conn:
            worked = run_once(
                conn,
                agent=agent,
                search=search,
                sender=sender,
                fixed_rule=rule,
            )
        if not worked:
            time.sleep(1)


if __name__ == "__main__":
    main()
