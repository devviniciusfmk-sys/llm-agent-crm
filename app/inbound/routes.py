"""Webhook and simulator. Both use the same signature check and store."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import uuid

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field, ValidationError, model_validator
from starlette.concurrency import run_in_threadpool

from app.inbound.parse import Rejected, normalize_phone, parse_notification
from app.inbound.store import MissingDatabase, store_messages

router = APIRouter()


def sign(secret: str, raw: bytes) -> str:
    digest = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return "sha256=" + digest


def _secret() -> str:
    secret = os.environ.get("WHATSAPP_APP_SECRET", "")
    if not secret:
        raise HTTPException(status_code=503, detail="webhook is not configured")
    return secret


def _check_signature(raw: bytes, supplied: str) -> None:
    expected = sign(_secret(), raw)
    if not hmac.compare_digest(expected.encode(), supplied.strip().encode()):
        raise HTTPException(status_code=401, detail="invalid signature")


def accept_delivery(raw: bytes, signature: str) -> dict[str, int]:
    """Shared path for /webhook and /simulator/messages."""
    _check_signature(raw, signature)
    try:
        messages = parse_notification(raw)
    except Rejected as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail) from None
    if not messages:
        return {"stored": 0}
    try:
        stored = store_messages(messages)
    except MissingDatabase:
        raise HTTPException(status_code=503, detail="database is not configured") from None
    return {"stored": stored}


class SimulatorIn(BaseModel):
    phone: str | None = None
    wa_user_id: str | None = None
    name: str = ""
    body: str = Field(min_length=1, max_length=4096)
    provider_message_id: str | None = Field(default=None, max_length=256)

    @model_validator(mode="after")
    def needs_one_identity(self) -> SimulatorIn:
        if not (self.phone or self.wa_user_id):
            raise ValueError("phone or wa_user_id is required")
        if self.phone and normalize_phone(self.phone) is None:
            raise ValueError("invalid phone")
        if self.wa_user_id is not None and not self.wa_user_id.strip():
            raise ValueError("invalid wa_user_id")
        return self


def simulator_payload(item: SimulatorIn) -> bytes:
    message_id = (item.provider_message_id or "").strip() or f"sim-{uuid.uuid4().hex}"
    message: dict[str, object] = {
        "id": message_id,
        "type": "text",
        "text": {"body": item.body},
    }
    contact: dict[str, object] = {"profile": {"name": item.name}}
    if item.phone:
        digits = normalize_phone(item.phone)
        if digits is None:
            raise HTTPException(status_code=422, detail="invalid phone")
        message["from"] = digits[1:]
        contact["wa_id"] = digits[1:]
    if item.wa_user_id:
        message["from_user_id"] = item.wa_user_id.strip()
        contact["user_id"] = item.wa_user_id.strip()
    payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "changes": [
                    {
                        "field": "messages",
                        "value": {"contacts": [contact], "messages": [message]},
                    }
                ]
            }
        ],
    }
    return json.dumps(payload, separators=(",", ":")).encode()


@router.get("/webhook", response_class=PlainTextResponse)
def verify_webhook(request: Request) -> PlainTextResponse:
    params = request.query_params
    expected = os.environ.get("WHATSAPP_VERIFY_TOKEN", "")
    supplied = params.get("hub.verify_token", "")
    challenge = params.get("hub.challenge")
    matches = bool(expected) and hmac.compare_digest(supplied.encode(), expected.encode())
    if params.get("hub.mode") == "subscribe" and challenge is not None and matches:
        return PlainTextResponse(challenge)
    raise HTTPException(status_code=403, detail="verification failed")


@router.post("/webhook")
async def receive_webhook(request: Request) -> dict[str, int]:
    raw = await request.body()
    signature = request.headers.get("X-Hub-Signature-256", "")
    return await run_in_threadpool(accept_delivery, raw, signature)


@router.post("/simulator/messages")
async def simulate_message(request: Request) -> JSONResponse:
    if os.environ.get("SIMULATOR") != "1":
        raise HTTPException(status_code=404, detail="simulator is off")
    try:
        item = SimulatorIn.model_validate(await request.json())
    except (ValidationError, json.JSONDecodeError):
        raise HTTPException(status_code=422, detail="invalid simulator message") from None
    raw = simulator_payload(item)
    result = await run_in_threadpool(accept_delivery, raw, sign(_secret(), raw))
    return JSONResponse(result, status_code=202)
