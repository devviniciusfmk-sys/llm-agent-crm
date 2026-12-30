"""What the model has to return. Anything else counts as an unavailable model."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, StrictBool, StrictInt

from contracts.interfaces import Intent

CustomerRequest = Literal["none", "change", "follow_up"]


def unwrap_json_fence(raw: str) -> str:
    """Remove one outer Markdown fence. Leave the entire body for schema validation."""
    if not isinstance(raw, str) or not raw.lstrip(" \t\r\n").startswith("```"):
        return raw
    opening, _, rest = raw.strip(" \t\r\n").partition("\n")
    if opening.removesuffix("\r").rstrip(" \t").lower() not in ("```", "```json"):
        return raw
    body, newline, closing = rest.rpartition("\n")
    if not newline or closing.lstrip(" \t") != "```":
        return raw
    return body


class ModelChange(BaseModel):
    """A request, not a decision. action stays a free string so the policy sees illegal ones."""

    action: str
    stage_key: str | None = None
    value_cents: StrictInt | None = None
    evidence_message_id: StrictInt
    evidence_quote: str


class ModelOutput(BaseModel):
    intent: Intent
    language: Literal["pt", "es", "en"] = "pt"
    reply: str | None = Field(default=None, max_length=4096)
    source_chunk_ids: list[StrictInt] = Field(default_factory=list)
    changes: list[ModelChange] = Field(default_factory=list, max_length=4)
    follow_up_title: str | None = Field(default=None, max_length=200)
    follow_up_in_hours: StrictInt | None = Field(default=None, ge=1, le=720)
    handoff: StrictBool = False
    # Missing and null are not none. The description is part of the schema sent to the model.
    customer_request: CustomerRequest | None = Field(
        default=None,
        description=(
            "none: the customer asked for no registration, change or follow-up. "
            "change: they asked to register or change a deal, a proposal or their data. "
            "follow_up: they asked to be contacted later. "
            "The reply must not say that anything was registered, scheduled or changed."
        ),
    )
