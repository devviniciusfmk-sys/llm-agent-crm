"""Receive signed WhatsApp Cloud API notifications."""
from __future__ import annotations

import hmac
import os
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from .queue import enqueue

app = FastAPI(title="llm-agent-crm")


class Contact(BaseModel):
    wa_id: str
    profile: dict[str, str] = Field(default_factory=dict)


class Text(BaseModel):
    body: str


class Message(BaseModel):
    id: str = Field(min_length=1)
    phone: str = Field(alias="from", min_length=1)
    type: str
    text: Text | None = None


class Value(BaseModel):
    contacts: list[Contact] = Field(default_factory=list)
    messages: list[Message] = Field(default_factory=list)


class Change(BaseModel):
    field: str
    value: Value


class Entry(BaseModel):
    changes: list[Change]


class Notification(BaseModel):
    object: Literal["whatsapp_business_account"]
    entry: list[Entry]


@app.get("/webhook", response_class=PlainTextResponse)
async def verify_webhook(request: Request):
    params = request.query_params
    expected = os.getenv("WHATSAPP_VERIFY_TOKEN")
    supplied = params.get("hub.verify_token", "")
    if (expected and params.get("hub.mode") == "subscribe" and "hub.challenge" in params
            and hmac.compare_digest(supplied.encode(), expected.encode())):
        return params["hub.challenge"]
    raise HTTPException(403, "verification failed")


@app.post("/webhook")
async def receive_message(request: Request):
    body = await request.body()
    secret = os.getenv("WHATSAPP_APP_SECRET")
    if not secret:
        raise HTTPException(503, "webhook is not configured")
    signature = "sha256=" + hmac.digest(secret.encode(), body, "sha256").hex()
    supplied = request.headers.get("X-Hub-Signature-256", "")
    if not hmac.compare_digest(signature.encode(), supplied.encode()):
        raise HTTPException(401, "invalid signature")

    try:
        notification = Notification.model_validate_json(body)
    except ValidationError:
        raise HTTPException(422, "invalid notification") from None

    inbound = []
    for entry in notification.entry:
        for change in entry.changes:
            if change.field != "messages":
                continue
            names = {c.wa_id: c.profile.get("name", "") for c in change.value.contacts}
            for msg in change.value.messages:
                if msg.type == "text":
                    if msg.text is None:
                        raise HTTPException(422, "text message requires a body")
                    inbound.append(dict(provider_id=msg.id, phone=msg.phone,
                                        name=names.get(msg.phone, ""), text=msg.text.body))
    return {"enqueued": await run_in_threadpool(enqueue, inbound)}


@app.get("/health")
def health():
    from .queue import get_connection

    with get_connection() as db:
        row = db.execute("SELECT count(*) FROM conversations WHERE mode = 'human'").fetchone()
    return {"status": "ok", "handoffs_pending": row[0]}
