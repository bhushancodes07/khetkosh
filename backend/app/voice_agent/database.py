from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import text

from ..db import get_engine, get_service_session
from ..models import Call
from ..registration import (
    create_call as _create_call,
    finish_call as _finish_call,
    list_calls as _list_calls,
    record_call_error as _record_call_error,
    record_telephony_event as _record_telephony_event,
    save_confirmed_voice_intake,
    set_call_language,
    set_transcript_consent as _set_transcript_consent,
)


def initialize_database() -> None:
    """Verify PostgreSQL is reachable; table creation is exclusively Alembic-managed."""
    with get_engine().connect() as connection:
        connection.execute(text("SELECT 1"))


def create_call(session_id: str, language: str | None, transcript_consent: bool,
                channel: str = "browser", provider_call_id: str | None = None) -> None:
    with get_service_session() as db:
        _create_call(db, UUID(session_id), channel, transcript_consent, provider_call_id)
        if language:
            set_call_language(db, UUID(session_id), language)


def set_transcript_consent(session_id: str, consent: bool) -> None:
    with get_service_session() as db:
        _set_transcript_consent(db, UUID(session_id), consent)


def set_preferred_language(session_id: str, language: str) -> None:
    with get_service_session() as db:
        set_call_language(db, UUID(session_id), language)


def save_farmer_details(session_id: str, details: dict[str, Any]) -> dict[str, str]:
    with get_service_session() as db:
        return save_confirmed_voice_intake(db, UUID(session_id), details)


def finish_call(session_id: str, duration: int, transcript: list[dict[str, str]], transcript_consent: bool) -> None:
    with get_service_session() as db:
        call = db.get(Call, UUID(session_id))
        if call is None:
            raise LookupError("Call session does not exist.")
        consent = bool(call.transcript_consent and transcript_consent)
        _finish_call(db, UUID(session_id), duration, transcript if consent else [])


def record_save_error(session_id: str, message: str) -> None:
    with get_service_session() as db:
        _record_call_error(db, UUID(session_id), message)


def list_calls(limit: int) -> list[dict[str, Any]]:
    with get_service_session() as db:
        return _list_calls(db, limit)


def record_telephony_event(provider_call_id: str, event: str, from_number: str | None,
                           to_number: str | None, payload: dict[str, Any]) -> None:
    with get_service_session() as db:
        _record_telephony_event(db, provider_call_id, event, from_number, to_number, payload)
