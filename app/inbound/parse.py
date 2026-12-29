"""Turn a Meta payload into inbound messages. No database and no LLM."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

_PHONE = re.compile(r"^\+?[1-9]\d{7,14}$")
_SAFE_TYPE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_MEDIA = {"audio": "[audio]", "image": "[image]", "sticker": "[sticker]"}


class Rejected(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail
        super().__init__(detail)


@dataclass(frozen=True)
class Inbound:
    provider_message_id: str
    phone: str | None
    wa_user_id: str | None
    name: str
    body: str
    handoff: bool


class TextBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    body: str


class MetaContact(BaseModel):
    model_config = ConfigDict(extra="ignore")
    wa_id: str | None = None
    user_id: str | None = None
    profile: dict[str, str] = Field(default_factory=dict)


class MetaMessage(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)
    id: str = Field(min_length=1, max_length=256)
    phone: str | None = Field(default=None, alias="from")
    from_user_id: str | None = None
    type: str
    text: TextBody | None = None


class MetaValue(BaseModel):
    model_config = ConfigDict(extra="ignore")
    contacts: list[MetaContact] = Field(default_factory=list)
    messages: list[MetaMessage] = Field(default_factory=list)


class MetaChange(BaseModel):
    model_config = ConfigDict(extra="ignore")
    field: str = ""
    value: MetaValue = Field(default_factory=MetaValue)


class MetaEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")
    changes: list[MetaChange] = Field(default_factory=list)


class Notification(BaseModel):
    model_config = ConfigDict(extra="ignore")
    object: Literal["whatsapp_business_account"]
    entry: list[MetaEntry] = Field(default_factory=list)


def normalize_phone(value: str | None) -> str | None:
    """Meta sends the phone without '+'. The database stores it with '+'."""
    if not value:
        return None
    compact = re.sub(r"[\s().-]", "", value.strip())
    if not _PHONE.fullmatch(compact):
        return None
    return compact if compact.startswith("+") else f"+{compact}"


def _identity(message: MetaMessage) -> tuple[str | None, str | None]:
    phone = normalize_phone(message.phone)
    user_id = (message.from_user_id or "").strip() or None
    if user_id and len(user_id) > 256:
        raise Rejected(422, "identity is too long")
    if phone and user_id and user_id.lstrip("+") == phone.lstrip("+"):
        user_id = None
    if message.phone and phone is None and user_id is None:
        raw = message.phone.strip()
        if not raw or len(raw) > 256:
            raise Rejected(422, "identity is too long")
        user_id = raw
    if phone is None and user_id is None:
        raise Rejected(422, "message has no identity")
    return phone, user_id


def _body(message: MetaMessage) -> tuple[str, bool]:
    kind = message.type.strip().lower()
    if kind == "text":
        if message.text is None:
            raise Rejected(422, "text message requires a body")
        if len(message.text.body) > 4096:
            raise Rejected(422, "text message is too long")
        return message.text.body, False
    if kind in _MEDIA:
        return _MEDIA[kind], True
    label = kind if _SAFE_TYPE.fullmatch(kind) else "unsupported"
    return f"[{label}]", True


def _name(contacts: list[MetaContact], phone: str | None, user_id: str | None) -> str:
    digits = phone[1:] if phone else None
    for contact in contacts:
        same_phone = digits is not None and contact.wa_id == digits
        same_user = user_id is not None and contact.user_id == user_id
        if same_phone or same_user:
            return (contact.profile.get("name") or "")[:200]
    return ""


def parse_notification(raw: bytes) -> list[Inbound]:
    try:
        notification = Notification.model_validate_json(raw)
    except ValidationError:
        raise Rejected(422, "invalid notification") from None
    found: list[Inbound] = []
    for entry in notification.entry:
        for change in entry.changes:
            if change.field != "messages":
                continue
            for message in change.value.messages:
                phone, user_id = _identity(message)
                body, handoff = _body(message)
                found.append(
                    Inbound(
                        provider_message_id=message.id,
                        phone=phone,
                        wa_user_id=user_id,
                        name=_name(change.value.contacts, phone, user_id),
                        body=body,
                        handoff=handoff,
                    )
                )
    return found
