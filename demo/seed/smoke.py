"""The README walkthrough over real HTTP, against a running API and worker.

BASE_URL=http://127.0.0.1:8000 DEMO_PASSWORD=... python -m demo.seed.smoke
"""
from __future__ import annotations

import os
import time
from urllib.parse import urlsplit

import httpx

from demo.seed.workspace import SCRIPT_NAME, SCRIPT_PHONE

WAIT_SECONDS = 60
QUESTION = "What does the solar panel warranty cover?"
REQUEST = "Can you send me a quote?"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


class Refused(SystemExit):
    """Reject unsafe walkthrough input."""


def local_origin(url: str) -> str:
    parts = urlsplit(url)
    if (
        parts.scheme not in ("http", "https")
        or parts.hostname not in LOCAL_HOSTS
        or parts.username is not None
        or parts.password is not None
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
    ):
        raise Refused("refused: the API must be a plain local origin, like http://127.0.0.1:8000")
    return f"{parts.scheme}://{parts.netloc}"


def wait_for(what: str, check):
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        try:
            found = check()
        except httpx.TransportError:
            found = None
        if found:
            return found
        time.sleep(1)
    raise SystemExit(f"timed out waiting for {what}")


def main() -> None:
    base = local_origin(os.environ.get("BASE_URL", "http://127.0.0.1:8000"))
    with httpx.Client(base_url=base, timeout=10) as http:
        wait_for("the API", lambda: http.get("/health").status_code == 200)
        login = http.post(
            "/api/login",
            json={"email": "morgan@demo.test", "password": os.environ["DEMO_PASSWORD"]},
        )
        login.raise_for_status()
        # The cookie is Secure, so the client would not send it back over plain HTTP by itself.
        http.headers["Cookie"] = f"crm_session={login.cookies['crm_session']}"

        def say(text: str) -> None:
            http.post(
                "/simulator/messages",
                json={"phone": SCRIPT_PHONE, "name": SCRIPT_NAME, "body": text},
            ).raise_for_status()

        def script_deal():
            board = http.get("/api/board").raise_for_status().json()
            deals = [d for stage in board["stages"] for d in stage["deals"]]
            return next(d for d in deals if d["contact"]["phone"] == SCRIPT_PHONE)

        say(QUESTION)
        conversation = wait_for("the conversation", lambda: script_deal()["conversation_id"])

        def cited_reply():
            rows = http.get(f"/api/conversations/{conversation}/messages").raise_for_status().json()
            return [m for m in rows if m["author"] == "agent" and m["sources"]]

        wait_for("a reply with a source", cited_reply)
        say(REQUEST)
        wait_for("a proposal to approve", lambda: script_deal()["pending_proposals"])
    print("smoke ok: cited reply and pending proposal")


if __name__ == "__main__":
    main()
