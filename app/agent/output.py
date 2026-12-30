"""What the model has to return. Anything else counts as an unavailable model."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, StrictBool, StrictInt

from contracts.interfaces import Intent

CustomerRequest = Literal["none", "change", "follow_up"]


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
    # Absent and "none" mean the customer did not ask for a write. The frozen list stays the barrier.
    customer_request: CustomerRequest = "none"
