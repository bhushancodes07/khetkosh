from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Language = Literal["hi", "mr", "en"]


class StartSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: Language = "en"
    transcript_consent: bool = False


class StartSessionResponse(BaseModel):
    session_id: str
    session_token: str
    websocket_path: str
    model: str
    transcript_consent: bool


class FarmerDetails(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: str = Field(min_length=2, max_length=120)
    mobile_number: str | None = Field(default=None, max_length=20)
    village: str = Field(min_length=1, max_length=120)
    district: str = Field(min_length=1, max_length=120)
    state: str = Field(min_length=1, max_length=120)
    crop_type: str = Field(min_length=1, max_length=80)
    residue_type: str = Field(min_length=1, max_length=100)
    quantity: float = Field(gt=0, le=1_000_000)
    quantity_unit: Literal["kg", "quintal", "tonne"]
    availability_period: str = Field(min_length=2, max_length=120)
    preferred_language: Language
    contact_consent: bool

    @field_validator("mobile_number")
    @classmethod
    def validate_mobile(cls, value: str | None) -> str | None:
        if value is not None:
            value = value.strip()
            if not value:
                return None
            digits = "".join(char for char in value if char.isdigit())
            if not 10 <= len(digits) <= 13:
                raise ValueError("Enter a valid phone number, or leave it blank.")
        return value


class SubmitConfirmedRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmed: Literal[True]
    details: FarmerDetails


class TelephonyWebhookEvent(BaseModel):
    """Minimal inbound-call event shape; provider mapping is configured separately."""
    model_config = ConfigDict(extra="allow")
    event: str = Field(min_length=1, max_length=80)
    call_id: str = Field(min_length=1, max_length=200)
    from_number: str | None = Field(default=None, max_length=40)
    to_number: str | None = Field(default=None, max_length=40)
    occurred_at: str | None = Field(default=None, max_length=80)
